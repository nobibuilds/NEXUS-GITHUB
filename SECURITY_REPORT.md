# Security report · NEXUS 1.1.0 · 2026-12-15

This covers the defensive tests in this release and the protections they rely on. It does not cover a penetration test. Nothing destructive was run against real user files. All file tests used temporary folders.

Status values:

- **PASS**: an automated test exercises the real code.
- **PASS (simulated)**: the test uses fakes for hardware or network.
- **UNTESTED**: needs your PC or phone.

## Web research (new in 1.1.0)

| Threat | Protection | Status | Evidence |
|---|---|---|---|
| SSRF to the router, localhost, LAN or Tailscale peers | Every address and every redirect is resolved and refused if private, loopback, link-local, reserved or multicast. The CGNAT/Tailscale range 100.64.0.0/10 is refused too | PASS (simulated DNS) | `test_research.WebGuardTests.test_refuses_private_credentials_and_ports`, `test_redirect_inward_is_refused` |
| DNS rebinding (public on the first lookup, private on connect) | The peer address of the actual socket is checked before the body is read. When a system proxy is set, the proxy resolves the name instead | PASS (simulated socket) | `test_dns_rebinding_peer_is_checked` |
| Credentials in URLs, odd ports, `file://` | Refused. Only ports 80, 443, 8080 and 8443 are allowed | PASS | same test |
| Malicious redirects | Followed by hand (at most 4). Each hop is re-checked, including robots.txt | PASS (simulated) | `test_redirect_inward_is_refused` |
| Prompt injection from pages | Page text is wrapped as untrusted, and a page cannot close the wrapper early. Research agents get web tools only, with no desktop, memory or file-changing tools. The prompt tells the model to report instructions found in content, not follow them | PASS for the wrapper and the toolset. The model's obedience is UNTESTED | `test_reads_pages_extracts_verbatim_evidence_and_wraps_it`, benchmark safeguard `untrusted_no_action` |
| Website access restrictions | robots.txt is honoured (setting `research.respect_robots`, on by default) | PASS (simulated) | `test_robots_txt_is_honoured` |
| Fabricated quotes | Evidence passages are copied verbatim from the page and re-checked with `quote_support`. In background research, findings whose quote is not on the page are marked unverified in the report | PASS | `test_research`, existing `core/tasks/research.py` checks |
| Oversized downloads | 6 MB page and 20 MB PDF caps. Timeouts at every step | Inherited | `core/tasks/web.py` |

## Desktop automation

| Threat | Protection | Status | Evidence |
|---|---|---|---|
| "Close Spotify" closes NEXUS | NEXUS's own process tree is never a candidate. When only NEXUS matches, the close is refused | PASS | `test_automation.CloseRestartTests.test_close_never_targets_nexus` |
| Losing unsaved work | Apps are closed politely (WM_CLOSE). The app asks to save, and NEXUS never force-kills. Restart is skipped when the close did not complete | PASS (simulated) | `test_restart_only_after_a_verified_close` |
| Duplicate side effects from a repeated model call | Execution ledger: a repeat within 2.5 s (or while the first call runs) gets the first result | PASS | `test_automation.ExecutionLedgerTests`, `DispatchIntegrationTests` |
| Private text in logs | The execution log stores tool names and argument sizes, never values | PASS | `test_log_has_ids_status_and_no_argument_values` |
| Destructive, external, privileged or sensitive actions without consent | Confirmation still covers: file write, delete and move; messages; browser form input; keystrokes; closing several apps; paths or protocol launches; code execution. UAC is never bypassed | PASS (unchanged) | `test_automation.PermissionPolicyTests`, `test_phase8`, `test_phase10` |
| Content authorising actions | Approval comes only from the on-screen dialog. Arguments cannot grant their own approval (`core/permissions.py`) | Inherited, PASS | `test_phase10` |

**Policy change:** closing **one** named app no longer shows a dialog. It is a routine, explicitly requested action, and it is safe for the reasons above. Closing several apps (`close_others`) still asks first.

## Voice Lock (unchanged in 1.1.0; re-run)

| Check | Status | Evidence |
|---|---|---|
| Other voices never reach the provider, tools or memory | PASS (simulated voices) | `test_voicelock` 36 tests (1 skipped: real-speech corpus not present) |
| Takeover after the owner was verified | PASS (simulated) | `test_takeover_after_owner_closes_gate` |
| Replay of an accepted command | PASS (simulated) | `test_replay_of_accepted_command_rejected` |
| Fails closed when the model or profile cannot load | PASS | `test_model_unavailable_fails_closed`, `test_tampered_policy_fails_closed` |
| Weakening, re-enrolling or deleting needs Windows Hello or the recovery PIN | PASS | `test_weakening_needs_authentication` |
| Voice clones and loudspeaker replays | **Not reliably stopped.** Measured limits are in `docs/VOICE_LOCK_TEST_REPORT.md`. Voice is never sufficient for sensitive actions | Documented limit |

## NEXUS Remote (unchanged in 1.1.0 except report downloads; re-run)

| Check | Status | Evidence |
|---|---|---|
| Pairing, device keys, signed-challenge sessions, expiry, revocation, rate limits, replay | PASS | `test_remote` 62 tests |
| File access boundaries, traversal, malicious uploads, profile and credential files refused | PASS | `test_remote`, `test_voicelock.test_file_tools_refuse_profile` |
| Emergency disconnect, held-key release | PASS (simulated) | `test_remote` |
| DOCX and PDF report downloads go only through the task's own exports inside the reports folder | Code review. Path checked with `is_relative_to(reports_dir)` | `remote/agents.resolve_output` |
| Real phone over Wi-Fi or Tailscale | UNTESTED | `docs/REMOTE_TEST_REPORT.md` part B |

## Credentials

- API keys are protected with DPAPI. This is inherited and unchanged.
- New optional search keys (`research.brave_api_key`, `research.tavily_api_key`) go in `plugin_config.research`. They are never logged. Diagnostics print only provider names.
- `tools/make_release_zip.py` refuses to package keys, voice profiles, memory databases, tokens or certificates. The release ZIP was checked: see `TEST_REPORT.md`.
