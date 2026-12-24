# Remote administration, multi-provider AI and OK/AI OK modes (0.2.9)

## Hosts (SSH)

Configuration: `~/.config/greyadm/hosts.json` (0600, user-managed; nothing
hardcoded):

```json
{"active": "contabo",
 "hosts": [{"name": "contabo", "hostname": "203.0.113.10", "port": 22,
            "username": "admin", "key": "~/.ssh/id_ed25519"}]}
```

- Control centre: press **h** → host manager (add/test/activate/remove).
  The active host is shown in the title bar on every screen.
- With a remote host active, read-only module listings (`base.run`) execute
  over SSH on the target. Host key verification is never disabled; the
  user's `~/.ssh/config` applies. Privileged operations always run through
  the local helper backend (documented limitation: remote root operations
  would need remote sudo configuration, out of scope).
- Connection testing uses BatchMode; passphrase-protected keys cannot be
  tested non-interactively (the app says so) but work interactively.

## Remote libvirt (Virtualisation module)

"Remote VM host (libvirt over SSH)" lists VMs, networks and storage pools
via virsh connection URIs `qemu+ssh://user@host/system`. virsh runs
locally and tunnels over SSH; the remote machine needs libvirtd only —
no virt-manager, no GreyADM. VM actions (start/shutdown/etc.) go through
the `virt_domain_action` op with a validated `uri` argument. Unavailable
libvirt/permissions/connection failures are reported as messages.

## AI providers

Configuration: `~/.config/greyadm/ai.json` (0600). Multiple saved
providers; the active one is marked `*`. Built-in presets (all URLs
editable): OpenAI, Anthropic, Google Gemini, DeepSeek, Ollama, LM Studio,
Custom. Protocols: `openai`, `openai-compatible` (Basalt, llama.cpp, vLLM,
Strata…), `anthropic` (x-api-key + anthropic-version, /v1/messages),
`gemini` (x-goog-api-key, models/{m}:generateContent). Keys may be empty;
masked in display; redacted from audit/logs. Legacy flat configs migrate
automatically.

## OK and AI OK

- **OK** (conventional): the LLM proposes allow-listed operations; each is
  previewed, confirmed and executed through the existing
  prepare/confirm/helper backend.
- **AI OK**: iterative loop (max 5 rounds): collect state → LLM proposes →
  duplicate attempts rejected → user approves each op → results fed back
  as history → final verify + verdict → audit. The LLM never receives a
  shell and cannot exceed the ops allow-list.

## sudoers note (0.2.9 fix)

A sudoers command spec without arguments matches only argument-less
invocations. The helper rule therefore allows arguments explicitly:
`NOPASSWD: /usr/bin/python3 /usr/lib/greyadm/greyadm/core/helper.py *`.
Without this, every privileged operation failed with "a password is
required" under `sudo -n`.