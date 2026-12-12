# Voiceour invariants

Every change keeps these. Before editing a subsystem, read its contract doc; AGENTS.md lists them.

- Recognition and text processing run on this Mac, and the four text stages stay deterministic. No model writes or rewrites the user's words, with one exception: the local polish seam (docs/text-pipeline.md › Polish), which runs only while the launch environment names a local model file, sends nothing anywhere, delivers a rewrite only when the deterministic guard accepts it, and keeps the text before polish on the History row. The app's network access is the pinned Granite model download and, only while Settings ▸ Memory ▸ Sort entries with Jev is on and a TypeSafe key is set, label requests to the fixed TypeSafe endpoint.
- Only `.normalText` targets receive a synthesized Cmd-V; every other target class is copy-only. Secure targets get a concealed, host-only copy and no History or ledger entry.
- The clipboard is write-only: write the transcript; never read, save or restore the user's previous clipboard.
- Recorded audio is temporary: remove it after success, cancellation, error and stale-file scavenging.
- Vocabulary changes only on an explicit user action.
- Verify offscreen and silently. Window activation, live keystrokes, speaker playback and microphone capture each need the user's agreement to that specific interruption; "test end-to-end" is not that agreement. Without it, report the live check as not run.
- Leave unrelated work untouched: never discard, stash, reset, rewrite or stage it; commit explicit file lists.
- On `main`, ship each verified change as its own scoped commit pushed to `origin/main`; this is standing authorization. On other branches, commit, and push only when asked. Fetch first, keep remote commits, never force-push, and open a PR only when asked or when branch protection requires it. Release tags and publication need the user's authorization in the current conversation.
