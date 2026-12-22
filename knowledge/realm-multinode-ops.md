# Realm Architecture, Multi-Node Operations, and Local Runbook

> Scope: Track A | Status: `[UPSTREAM]` vs `[FORK]` explicitly split (multi-node QUIC/PG is `[FORK]`-only, not upstreamed) | Baseline: 2026-12-22
> Covers: `d2-gateway`, `d2-server serve-realm`, `d2-link`, `d2-tickets`, `d2-transport`, `d2-reach`, local PG16 runbook, and node lifecycle.

## 1. Upstream TCP/`redb` vs Fork QUIC/PostgreSQL 16 Architecture

- **`[UPSTREAM]` (`5andr0/d2-gateway` & `d2-proto`):** TCP-only BNCS (`6112`) + MCP (`6113`) gateway, loopback RESP store (`--store-bind 127.0.0.1:6380`), single-file `redb` (`--database`) or basic PostgreSQL (`public.d2_gateway_values_v1`, `public.d2_gateway_profile_v1`), `D2PAIR.{LOAD1,SAVE1,SAVE2,SOJ1,SOJ2}`, ephemeral TLS helper `d2-realm-tls`, and single-host `d2-server serve-realm --store`.
- **`[FORK]` (`--features quic`, fork-only — not sent upstream):**
  - **QUIC-only Realm Online** (`d2-transport`, `d2-link`, `d2-tickets`); Single-Player (`serve-control`) and direct TCP/IP LAN (`serve-tcpip`) remain untouched TCP.
  - **Multi-node `d2-node/1` mTLS hub-node link (`--link-bind`):** Requires PostgreSQL 16 (`--link-bind` hard-rejects `redb` with `--link-bind requires --postgres`). Creates 15 `d2link.*` tables (`meta`, `nodes`, `node_certs`, `node_boots`, `account_bindings`, `dev_menu_accounts`, `games`, `leases`, `fences`, `save_groups`, `save_receipts`, `ticket_keys`, `node_key_acks`, `audit_events`, `audit_alerts`).
  - **Zero-TCP posture:** In `--link-bind` mode, the native KV store runs **in-process** (omits TCP `:6380`), and `--db-host` accepts Unix socket directories (e.g. `/run/postgresql`, validated against `..`, `//`, control chars) so PG16 can run with `listen_addresses = ''`.
  - **Non-destructive migration:** `d2-gateway migrate-redb-to-pg --database PATH --postgres --db-host ... [--dry-run] [--overwrite]` copies KV + profile tables from `redb` to PG16, skipping volatile keys.

## 2. QUIC ALPNs, Error Codes, and TLS Pinning `[FORK]`

| ALPN | Typical UDP Port | Purpose | Stream & Window Limits |
| --- | --- | --- | --- |
| `d2-gateway/1` | `6112` | Client <-> Gateway (BNCS + MCP) | `SERVER_MAX_BIDI_STREAMS=2` (1 BNCS + 1 MCP), 512 KiB conn / 1 MiB stream recv, 120 s idle |
| `d2-gs/1` | `4000` | Client <-> Game Node (D2GS) | Narrows to `GS_MAX_BIDI_STREAMS=1` after dispatch; 10 s handshake timeout |
| `d2-node/1` | `6114` | Hub <-> Game Node mTLS link | Served **alone** on link port (rejects `d2-gs/1`, `d2-gateway/1`, `d2-ping/1`). Narrows to `1` control bidi + `16` uni streams (`D2SG`/`D2JR`/`D2SR`), 8 MiB conn / 2 MiB stream |
| `d2-ping/1` | `6112` & `4000` | Lightweight RTT probe | Answered by gateway/game endpoints; `CANDIDATE_PING_TIMEOUT=1s` |

- **Application QUIC error codes (`d2-transport/src/quic/mod.rs`):** `MCPB` (`0x4D435042`, 2nd concurrent MCP stream; >16 closes conn), `ROLE` (`0x524F4C45`), `BUSY`, `NAUT` (node cert/proof refused), `LPRO` (link protocol violation), `LSUP` (superseded node), `LREV` (revoked node), `LBYE` (clean goodbye), `LREF` (hub refused/no room).
- **Congestion & watchdogs:** Default `cubic` (`--quic-cc cubic|bbr`, BBR opt-in); `DEFAULT_INITIAL_RTT=333ms`, `FIRST_STREAM_DEADLINE=5s`, `DEFAULT_OPEN_BI_TIMEOUT=10s`, `WATCHDOG_TICK=1s`, `DEFAULT_REBIND_COOLDOWN=2s`.
- **Trust & pinning:**
  - **Gateway (`6112`):** Realm CA (`--realm-ca-cert`) + up to 4 optional leaf SPKI SHA-256 pins (`--realm-spki-pin`). Channel binding exports 32 B via TLS exporter label `EXPORTER-Channel-Binding`.
  - **Game nodes (`4000`):** Self-signed per-node keypair (`node.{crt,key}`); clients pin the exact 32-byte **leaf DER SHA-256** delivered in `0xE4 JoinGameEndpoint.node_cert_sha256` with synthetic SNI suffix `.d2.invalid`. Nodes never hold the Realm CA private key.
  - **Node link (`6114`):** Hub enforces `NodeCertAllowlist` (from `d2link.node_certs`); node pins hub leaf DER SHA-256 from its `LinkBundle`.

## 3. Join Tickets (`d2-tickets`) and Custom Opcodes (`0xE4`–`0xE7`) `[FORK]`

### 280-Byte Ed25519 Join Tickets (`d2-proto/crates/d2-tickets`)

- Fixed **280 bytes** (`TICKET_BODY_LEN = 216` + `TICKET_SIG_LEN = 64`), Ed25519 over `SIGNING_DOMAIN = b"d2-tickets/v1\0"`.
- **Flags:** `FLAG_HARDCORE = 0x01`, `FLAG_ASSERTION = 0x02` (reserved, must be `0`), `FLAG_LADDER = 0x04`, `FLAG_DEV_MENU = 0x08`.
- **Bounds & replay:** `TICKET_TTL_MS = 30_000`, `DEFAULT_CLOCK_SKEW_MS = 5_000`, bounded `MAX_REPLAY_ENTRIES = 4096`. Cryptographically bound to hub `incarnation` (16 B), `node_id`, `game_uid`, `account_ref`, `identity_ref`, `mod_manifest_sha256`, and `key_id`.
- **Key rotation:** `d2-gateway key stage|activate|retire|emergency` — hub syncs keys to nodes via `KeysUpdate`/`KeysAck` before minting.

### Wire Extensions (`0xE4`–`0xE7`)

| Opcode | Channel / Dir | Payload & Semantics |
| --- | --- | --- |
| **`0xE4`** | MCP S->C (`JoinGameEndpoint`) | `{ version: 1, flags (0x01=player_hosted, 0x02=reissue), request_id, candidates (1..=4 distinct SocketAddr), node_cert_sha256: [u8; 32], reach: Direct\|Punch, ticket: 280 B }`. |
| **`0xE5`** | MCP Bidir (`RealmRegions`) | **C->S:** `RequestCatalog` or `CreateGamePreference { request_id, preferred_region, allow_community, client_rtts }` sent right before `0x03 CreateGame`. **S->C:** `RegionsCatalog { regions }` (`region_id`, `label`, `tier`, `player_hosted`, `host_name`, `probe_addrs`, `active_games`, `free_seats`) and `GameMeta`. |
| **`0xE6`** | BNCS Bidir (`RealmIdentityProof`) | S->C `Challenge` / `Result { code }`; C->S proof bound to `EXPORTER-Channel-Binding` (<= 8192 B, 20 B `machine_hash`). Commits `(account_key -> user_hash)` in `d2link.account_bindings`; conflicts return code `2` (`BoundToAnotherIdentity`). |
| **`0xE7`** | BNCS Bidir (`EnrollCommunityNode`) | Requires QUIC + `0xE6`-verified identity. Carries `(node_fp, mod_manifest_sha256, region, label, max_seats)`. Error codes: `1=IdentityRequired`, `2=ManifestMismatch`, `3=RateLimited`, `4=InvalidRegion`, `5=InvalidLabel`, `6=InvalidMaxSeats`, `7=NodeLimitReached`, `8=AccountBanned`, `9=Disabled`, `10=InternalError`. Returns `LinkBundle`, endpoint, `expires_at_unix`. |

## 4. Regions, `d2-reach` Hole-Punching, Global Chat, and Dev-Menu Allowlist `[FORK]`

- **Regions & official-only Auto isolation (`d2-gateway/src/realm/gateway/games/link.rs`):**
  - `RegionsCatalog` aggregates `tier=1` (official) nodes by `region_id` and lists `tier=2` (community) nodes individually by `node_id` (`player_hosted = true`).
  - **`Auto` (`preferred_region == None`) schedules strictly on `tier=1` official nodes**, sorted by `(client_rtt_ms, used_seats, node_id)`. Community (`tier=2`) nodes are selected **only** when `preferred_region` matches **AND** `allow_community == true`.
  - Clients probe `probe_addrs` in parallel via `d2-ping/1` (`PingClient`) and sort connection candidates by measured RTT.
- **`d2-reach` UDP hole-punching (`d2-transport/src/quic/reach.rs`):**
  - Nodes dial `:6114` from their `:4000` `QuicEndpoint` socket and clients dial `:6112` from `[::]:0`, so the hub observes both reflexive `(public_ip, public_port)` endpoints with zero extra public IPs.
  - Fixed **24-byte** packet: `PUNCH_MAGIC = b"D2PN"`, `PUNCH_VERSION = 1u32` LE, 16-byte MAC `SHA-256(nonce_hash || dir_u8)[..16]` (`ClientToNode=1`, `NodeToClient=2`, constant-time verified via `ring`). Default burst: `8` packets every `180 ms`. Intercepted in `WatchedUdpSocket` without disturbing Quinn; triggered by `ControlFrame::PunchHint` and `0xE4 JoinReach::Punch`.
- **IPv6 dual-stack:** `0.0.0.0:p` binds dual-stack `[::]:p` (`set_only_v6(false)`). Nodes auto-discover global unicast IPv6 (`2000::/3`). Gateway `candidate_ip_allowed` rejects RFC 1918/CGNAT/link-local/IPv4-mapped IPv6 unless `allow_local` (loopback dev) or explicitly in `--advertise`.
- **Global Chat (`d2-gateway/src/realm/gateway/chat.rs`):** Enabled by default per BNCS session. Commands: `/g <msg>` (`/global`, `/all`), `/global on`, `/global off`, `/help`. Max `200` chars (`1024 B` raw cap, outbox `256`). Strips `ÿc<code>`, `|cAARRGGBB`, `|r`, and control chars; uses authoritative `Subscriber.character` (never client-supplied `EnterChat.username`) and server-only `SID_CHATEVENT` **bit 31** (`GLOBAL_CHAT_EVENT_FLAG = 0x8000_0000`) to prevent spoofing while staying readable as `[Global] <Char>: <msg>` on older clients.
- **Dev-Menu Allowlist:** Gateway grants `FLAG_DEV_MENU` (`0x08`) in Ed25519 `JoinTicket` from `d2link.dev_menu_accounts` (`d2-gateway dev-menu grant|revoke|list --account NAME [--note TEXT]`), CLI `--dev-menu-accounts a,b`, or env `D2_GATEWAY_DEV_MENU_ACCOUNTS`. In `--link-bundle` mode, `d2-server` refuses local `--dev-menu-accounts` and trusts only `FLAG_DEV_MENU`.

## 5. Local Multi-Node Runbook (Rootless PG16 + Gateway + 1–2 Nodes + Client)

```bash
# 0. Rootless PostgreSQL 16 (TCP loopback; for zero-TCP prod parity use -c listen_addresses='' and --db-host "$RUN/pgsock")
RUN=/tmp/local-realm
DATA_DIR=/path/to/D2R            # read-only retail D2R build 95032 (.build.info + Data/)
MODS_DIR=/path/to/mods           # omit on BOTH gateway & nodes for vanilla 3.4
mkdir -p "$RUN"/{pgdata,pgsock,logs,pki,bundles,journal,mirror,keys} && chmod 700 "$RUN/keys"

initdb -D "$RUN/pgdata" -U postgres --auth=trust -E UTF8 --locale=C
pg_ctl -D "$RUN/pgdata" -o "-p 54329 -c listen_addresses=127.0.0.1 -k $RUN/pgsock" \
  -l "$RUN/logs/postgres.log" -w start
createdb -h 127.0.0.1 -p 54329 -U postgres d2e2e

# 1. Generate self-signed identities (hub + node 1 + optional node 2)
HUB_FP=$(d2-server node-identity --quic-identity "$RUN/pki/hub" --print-fp | awk '{print $NF}')
N1_FP=$(d2-server  node-identity --quic-identity "$RUN/pki/n1"  --print-fp | awk '{print $NF}')
N2_FP=$(d2-server  node-identity --quic-identity "$RUN/pki/n2"  --print-fp | awk '{print $NF}')

# 2. Offline admin setup (MUST run before starting gateway; acquires PG advisory HUB_LOCK)
PG_ARGS="--postgres --db-host 127.0.0.1 --db-port 54329 --db-user postgres --db-name d2e2e \
  --link-journal-dir $RUN/journal --link-journal-mirror $RUN/mirror"

d2-gateway node add $PG_ARGS --id n1 --fp "$N1_FP" --gsid 1 --tier operator \
  --region reg-a --label RegionA --max-seats 64 \
  --hub-endpoint 127.0.0.1:6114 --hub-fp "$HUB_FP" --bundle-out "$RUN/bundles/n1.bundle"

# Optional second node:
d2-gateway node add $PG_ARGS --id n2 --fp "$N2_FP" --gsid 2 --tier operator \
  --region reg-b --label RegionB --max-seats 64 \
  --hub-endpoint 127.0.0.1:6114 --hub-fp "$HUB_FP" --bundle-out "$RUN/bundles/n2.bundle"

# REQUIRED: stage + activate signing key 1 (without an active key, every CreateGame fails realm-down!)
d2-gateway key stage    $PG_ARGS --key-id 1 --ticket-key-dir "$RUN/keys"
d2-gateway key activate $PG_ARGS --key-id 1

# 3. Start d2-gateway (wait for "gateway quic listening" and "link endpoint listening")
d2-gateway --profile 3.4 --server-exe "$(command -v d2-server)" --data-dir "$DATA_DIR" \
  --mods-dir "$MODS_DIR" $PG_ARGS --bind 127.0.0.1:6112 --realm LocalRealm \
  --quic-only --quic-identity "$RUN/pki/hub" \
  --link-bind 127.0.0.1:6114 --link-public-endpoint 127.0.0.1:6114 \
  --ticket-key-dir "$RUN/keys" --require-identity --advertise 127.0.0.1

# 4. Start node 1 (and optional node 2 on :4001 with --gsid 2 --game-id 100)
d2-server --mods-dir "$MODS_DIR" serve-realm --d2r --shared-stash --data-dir "$DATA_DIR" \
  --quic-only --listen 127.0.0.1:4000 --advertise 127.0.0.1 --quic-threads 1 \
  --quic-identity "$RUN/pki/n1" --realm-proof --link-bundle "$RUN/bundles/n1.bundle" \
  --gsid 1 --game-id 1 --game-count unlimited --game-slots 8 --live-world --write-saves

# 5. Connect d2r-client (dev self-signed CA = hub.crt)
d2r-client --rust-gateway --d2r --shared-stash --quic-only \
  --realm-ca-cert "$RUN/pki/hub.crt" --mods-dir "$MODS_DIR" realm --server 127.0.0.1:6112

# Clean teardown: stop client -> d2-server (SIGTERM) -> d2-gateway (SIGTERM) -> pg_ctl -m fast stop
```

- **Hard prerequisites:** (1) `--link-journal-dir` and `--link-journal-mirror` must canonicalize to **two distinct directories**; (2) at least one ticket key must be staged + activated; (3) for simple 1-node loopback without PG, use `--database $RUN/realm.redb --store-bind 127.0.0.1:6380` on gateway and `--store 127.0.0.1:6380` on `d2-server`; (4) running `d2-gateway` PG `#[ignore]` tests requires `D2_GATEWAY_TEST_PG_PORT=54329` (plus `D2_SERVER_BIN`/`D2_SERVER_TEST_DATA` for `tests/realm.rs`).

### Manifest Digest Auto-Derivation and Mismatch Trap `[FORK]`

- `d2-gateway` automatically derives the canonical `mod_manifest_sha256` from `--mods-dir` when `--manifest-sha256` is omitted, logging `link mod manifest sha256 <hex>` at startup.
- Mismatches log `link hello refused: ... reason="mod manifest mismatch" ... expected=<hex> got=<hex>` on the gateway and rate-limited (`30 s`) warnings on the node.
- **Trap:** If `--mods-dir` differs by even one enabled `server`/`both` mod (e.g. `median-xl-2012-dev-menu` present on nodes/clients but missing on hub) or a stale `--manifest-sha256` overrides auto-derivation, nodes are rejected.

## 6. Node Lifecycle, Saves, Audit Alerts, and Recovery `[FORK]`

### Enrollment and Exit Codes

- **Official (`tier=1`, `operator`):** Generate keypair locally via `d2-server node-identity`; run offline `d2-gateway node add` (holding `HUB_LOCK`); distribute only the non-secret `.bundle`. Rotate keys with `node rekey` -> cut over -> `node rekey-finish`.
- **Community (`tier=2`, `community`):** Live `0xE6` + `0xE7` over QUIC `:6112`. Rate-limited to `5` enrolls per `10 min` per `identity_hash` (`MAX_RATE_KEYS=16_384`), capped at `MAX_COMMUNITY_SEATS=64`; hub calls `LinkHub::reload_certs()` live (zero restart) and forces `player_hosted=true`.
- **Node exit codes (`d2-link/src/lib.rs`, `d2-server/src/realm/link_backend/fsm.rs`):**
  - **`0`**: Clean shutdown (`SIGTERM`/`SIGINT`/`SIGHUP`, Windows `Ctrl-C`/`CTRL_CLOSE_EVENT`, `--exit-on-input-end`, or `ControlFrame::Drain` + `--exit-on-drain`). Graceful drain sequence: `SaveReason::Shutdown` `D2SG` (`DRAIN_TIMEOUT=10s`) -> flush `D2JR` (`JOURNAL_DRAIN_TIMEOUT=2s`) -> `Goodbye` (`GOODBYE_FLUSH=1.5s`, `LBYE`).
  - **`75`** (`EXIT_CODE_SUPERSEDED`): Superseded by newer process (`LSUP`) or revoked (`LREV`). **Always set `RestartPreventExitStatus=75` in systemd units** to prevent restart loops.
  - **`76`** (`EXIT_CODE_FRESH_HELLO_EXPIRED`): Initial `Hello` did not complete within `FRESH_HELLO_LIFETIME_MS = 60_000 ms`.
  - **`78`** (`EXIT_CODE_VERSION_REFUSED`): Protocol/version refused (`LPRO`).

### Saves (`D2SG`/`D2SR`), Audit Journal (`D2JR`), and `t_save` Alerts

- **Wire limits:** `D2SR` (hub->node char+stash load, `<= 2 MiB + 1 KiB`), `D2SG` (node->hub atomic whole-game save group over QUIC uni-stream -> `T-SAVE` -> `SaveReceipt`, `<= 16 MiB + 64 KiB`, `MAX_IMAGE_LEN = 1 MiB`), `D2JR` (`<= 1 MiB`, 8 SHA-256 hash-chained `AuditEventKind`s: `ItemDrop`, `ItemTrade`, `StashDelta`, `XpGain`, `GoldDelta`, `BossKill`, `SeatJoin`, `SeatLeave` persisted in `d2link.audit_events`).
- **Periodic save interval:** **`60 s`** (`LINK_PERIODIC_SAVE_FRAMES = 1_500` frames at 25 fps) in `--link-bundle` mode vs **`~327.7 s`** (`DEFAULT_PERIODIC_SAVE_FRAMES = 8_192` frames, ~5.5 min) in single-host `--store` mode (override via `--periodic-save-frames N`).
- **Hub `t_save` anomaly alerts for `tier=2` (`d2link.audit_alerts`):** `invalid_save_header` (`high`), `level_jump` (`+20` levels in one save, `high`), `save_size_surge` (`+16_384 B`, `warn`), `stash_surge` (`+5_000_000` gold or `+64` items, `warn`), `invalid_stash_format` (`high`).

### Fencing Timers, IP Change, and `--restore-recovery`

- **Timers:** `HEARTBEAT_INTERVAL_MS = 2_000`. Remote hub: `LEASE_TTL = 30 s`, `FENCE_MARGIN = 5 s`, `DEGRADED_AFTER = 10 s`, `RECEIPT_TIMEOUT = 20 s`. Local loopback hub: `10 s` / `2 s` / `4 s` / `10 s`.
- **WAN IP change:** Hub echoes `observed_addr` on `Welcome`/`HeartbeatAck`; `d2-server` updates `GsEndpoint` via `LinkBackend::set_endpoint`. If link drops past fence margin, `FenceTracker` halts games cleanly with zero split-brain writes.
- **Disaster recovery (`--restore-recovery`):** Restoring a PostgreSQL snapshot requires `d2-gateway --restore-recovery --restore-generation N` where `N` strictly exceeds every prior journaled generation. This advances the 16-byte hub `incarnation`, cryptographically invalidating all pre-restore `JoinTicket`s (`WrongIncarnation`).

## 7. Status Note: Unmerged Community-No-Expiry / `admin.sock` Worktree — **IN-PROGRESS / PENDING SECURITY RE-CHECK**

> **STATUS: IN-PROGRESS (UNMERGED, PENDING FINAL SECURITY RE-CHECK)**
> On merged/live `<mod-branch>` (as of 2026-12-22):
> - Community (`tier=2`) nodes still enforce a **24-hour lease expiry** (`COMMUNITY_LEASE_DURATION = 24h`).
> - `d2-gateway node revoke` is **offline-only** (requires stopping `d2-gateway` due to `HUB_LOCK`), and no `hosting` subcommand exists.
> - `node-host --headless` (`1.1.0`) maps `d2-server` exit `75` to `1`, defeating `RestartPreventExitStatus=75`.
>
> The unmerged `feat/community-host-no-expiry` worktrees (`d2-gateway` + `d2r-mod-launcher`) implement:
> - Removal of 24h expiry (`expires_at = NULL` in PG, `u64::MAX` wire sentinel, finite `9999-12-31T23:59:59Z` journal timestamp fixing a live-reproduced PG 16 `ERROR: interval out of range` crash on `i64::MAX`).
> - Owner-only `admin.sock` (`SO_PEERCRED` UID check, atomic private-dir bind, request deadline) enabling live `node revoke` (~38–50 ms kill) and `hosting revoke|restore|list`.
> - `node-host --headless` passthrough of exit codes `75`/`76`/`78`.
>
> **Rollback caveat once merged:** Rollback to an older gateway remains safe *only until* the first `hosting revoke|restore` journal entry is written, after which older gateways cannot parse the authority journal.
