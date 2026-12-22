# Owner update: how the orchestrator reports to the human

The owner is not reading every diff. Send **one line per milestone, decision, or blocker**, and nothing else. Do
not narrate routine tool steps or send empty status pings.

## Shape

```text
<DONE|BLOCKED|NEED>: <one line: outcome with issue/PR number>. <Exact owner action needed, if any.>
```

Examples:

- `DONE: merged #42 (extended 0x1E gold framing) and verified all 8 classes offline; ready for next wave.`
- `NEED: #51 fixes a generic d2r-engine bug; approve opening an upstream PR to 5andr0? (yes/no)`
- `BLOCKED: release beta-1.0.2 passed verify_release_binaries.py; approve CDN upload and GitHub Latest publish? (yes/no)`

## Copy-paste blocks

When the human must run a command locally, state the directory, exact command, and expected output:

````text
Run from your mod repo root:

    python3 -m rustkit check-manifest mods/my-mod/mod.toml

Expected: `OK [target: ...]` with `errors=0`. Paste the last 10 lines if it differs.
````

## Rules
- Lead with the result (and honest before/after numbers for perf/visual work), not the process.
- State reasonable defaults you picked instead of asking about minor details.
- Always ask before anything public, paid, or destructive: publishing releases, changing repo visibility,
  force-pushing, deleting branches or saves, deploying servers, spending money, or touching a player install.
- Never ask for secrets, tokens, keys, or signing passwords in chat; instruct the owner to place them in an
  owner-managed file outside git or use their local auth tool.
- Size remaining work in rough LOC, never time.
- Put `BLOCKED:` first when stuck, naming the exact unblock condition.
- Record owner decisions in `docs/adr/` so you never ask twice.
