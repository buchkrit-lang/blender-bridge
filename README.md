# BlenderBridge

Let an AI agent create and render Blender scenes on your own computer, without screen control and without handing the agent your whole machine.

BlenderBridge is a tiny, dependency-free service that runs on your Mac. An agent sends it one Blender Python script per job over your private Tailscale network. The bridge runs Blender in background mode inside a dedicated jobs folder, then returns the exit code, log tail, and output files (renders, `.blend` files) to the agent, which can inspect the result and iterate.

## Why

AI agents are good at writing Blender Python (`bpy`), but the usual ways to let them drive Blender are awkward:

- Screen control is unavailable in many regions and fragile everywhere.
- Blender MCP addons expose an always-on socket that executes arbitrary Python inside a GUI session, with the full privileges of your user account.
- Cloud rendering costs money and moves your assets off your machine.

BlenderBridge takes a narrower path: a localhost-only service, exposed solely through Tailscale Serve, guarded by a token you generate, accepting structured jobs instead of a shell, running one job at a time with a hard timeout, and confining all work to `~/BlenderBridge/jobs/`.

## How it works

```
AI agent ──HTTPS over Tailscale──▶ bridge.py (127.0.0.1:3910 on your Mac)
                                      │  token check, one job at a time
                                      ▼
                                   Blender --background --python scene.py
                                      │
                                      ▼
                                   output files returned to the agent
```

## Quick start (macOS)

1. Install [Blender](https://www.blender.org/download/) and [Tailscale](https://tailscale.com/download).
2. Create the jobs folder and your token:

   ```bash
   mkdir -p ~/BlenderBridge/jobs/_inputs
   openssl rand -hex 24 > ~/BlenderBridge/.token
   chmod 600 ~/BlenderBridge/.token
   ```

3. Copy `bridge.py` to `~/BlenderBridge/bridge.py` and run it:

   ```bash
   python3 ~/BlenderBridge/bridge.py
   ```

4. Expose it to your tailnet only:

   ```bash
   /Applications/Tailscale.app/Contents/MacOS/Tailscale serve --bg --https=3910 http://127.0.0.1:3910
   ```

5. From your agent, check health and submit a job:

   ```bash
   curl -H "X-Bridge-Token: $TOKEN" https://your-mac.your-tailnet.ts.net:3910/health
   ```

   `POST /jobs` accepts JSON: `name`, `script_b64` (base64 Blender Python), optional `timeout_secs`, optional `blend_file` (a file you placed in `jobs/_inputs/`). The script receives its output directory as the argument after `--`. See `examples/test_scene.py`.

## Security model

- Binds to `127.0.0.1` only. Reachable solely through Tailscale Serve on your private tailnet.
- Every request needs your token in the `X-Bridge-Token` header, compared in constant time.
- No shell. Blender is executed directly with a fixed argument list.
- Jobs are confined to fresh folders under `~/BlenderBridge/jobs/`, one at a time, with script size and timeout limits.
- You can stop it any time by closing the Terminal window or turning off Tailscale Serve.

Note: a submitted script is Python running as your user inside Blender. Only give the token to agents you trust, exactly as you would a password.

## Status

Early but working: built and smoke-tested with Blender 5.3.0 on macOS, including a full round trip where an agent created a scene, rendered it with Cycles, and received the image back for inspection. Linux/Windows paths are not yet supported; contributions welcome.

## License

MIT
