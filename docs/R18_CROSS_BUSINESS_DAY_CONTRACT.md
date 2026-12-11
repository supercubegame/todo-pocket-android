# R18 short natural midnight draft contract (revised)

One campaign binds one immutable non-release APK pair and one execution run.
The execution source SHA, tree and run must all equal the pair build identity;
same SHA/tree with a different run is explicitly rejected.

Each API lane uses a fresh emulator and one continuous boot/serial. Required
clock events are `before_save -> saved -> after_midnight_reopen`, plus raw
`pre_midnight_stop` and `prelaunch_boundary` clock samples. The latter is a
new three-command device probe taken after the stopped snapshot and natural
wait, with a raw empty `pidof` receipt immediately before it. Its device date
and both host wall-bracket endpoints must be D+1 before `am start` is issued. Every probe retains stdout/stderr bytes,
return code, SHA-256, host wall/monotonic brackets, serial, runner scope and
execution identity. The independent replay recomputes date/uptime/boot from
those bytes, so changing a raw clock value and merely updating metadata hashes
cannot borrow stale event fields.

The only accepted cross-day lifecycle is:

1. Save the target draft explicitly through the visible product save action.
2. Issue exactly one force-stop before midnight and confirm `pidof` is absent.
3. Take a stopped, read-only DB/draft snapshot; this snapshot includes a real,
   non-empty neighbor draft created and saved through the UI.
4. Recompute the remaining wait after the stopped snapshot from actual current
   host wall and monotonic clocks; wait naturally with no launch, clock write,
   timer or checkpoint restore. The wait is bounded by 900 seconds, and a
   missed boundary produces no launch.
5. Take the raw D+1/stopped prelaunch probe, launch once, take the
   after-launch clock sample, then navigate from the existing live surface and
   explicitly recover the target draft before the read-only final snapshot. The target and every neighbor raw byte must match.

A missed natural boundary is `NOT_EXECUTED` and is never automatically rerun.
The host validator and report do not perform device I/O. Host integration
coverage uses controlled executor/clock/sleep only; it is not device
cross-day acceptance.
