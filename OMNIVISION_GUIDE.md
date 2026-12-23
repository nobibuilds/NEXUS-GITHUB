# NEXUS Omnivision

Launch **NEXUS_RUN.bat** on Windows. Open **Omnivision** with **Ctrl+Shift+O**. Enable **Share screen** for the current session. This grant also lets requested screen tools give the configured AI provider screen context. Leave private windows closed or excluded.

## Inspect a window

Choose **Inspect in 3s**, then focus the target app. Omnivision reads the foreground window on its current display. The preview uses that window's own pixels, including when its position is on the negative side of the virtual desktop. The tree shows the source, role, text and available actions. Hover over text to see its physical bounds. Native means the accessibility API reported the element. OCR and geometric candidates have no calibrated confidence. Shapes are hints and cannot authorize a click.

| Mode | Behavior |
| --- | --- |
| On demand | A requested inspection or the checks needed by a visual tool |
| Smart | Additional local accessibility observations after Operator launches, focus, restore, maximize and Notepad steps |
| Live | Starts only after **Start live**. A floating stop badge stays visible. Unchanged previews progressively slow sampling. |

Local OCR uses installed Windows recognition languages. It can miss small text. When **Local OCR** is checked, a changed preview is sent to a local Windows PowerShell process over stdin. No frame is written to disk. **Send preview to AI** deliberately shares the displayed preview and question with the configured provider ladder. This stops Live sampling. A preview older than 45 seconds cannot be sent. Existing voice screen questions can also request a single image via screen sharing.

**Pause capture** stops Live and clears observations. Use Operator pause to suspend a mission. **Emergency stop** interrupts desktop automation, revokes session sharing and releases held Remote inputs. Resume desktop actions manually in the Command Center. Revoking sharing stops capture. Live never starts automatically. No persistent screenshot history is enabled.

Use **Apply exclusions** to save comma-separated process names such as mail.exe. A protected input or suspected credential can block the entire window. Detection is imperfect. Close sensitive surfaces before sharing. Phone desktop streaming is an independent monitor-wide permission and can show other visible windows.

## Operator examples

* **What is this?** Point at a visible control in the active app. The voice tool can explain its accessible role and label. Local Operator returns the evidence.
* **Highlight Calibrate** locates a unique visible label. **Click Calibrate expecting Aligned** verifies that new text appears. **Click this** resolves the actual cursor target before policy evaluation. A state change without a matching postcondition may remain unverified.
* **Read screen**, **scan visible text**, **previous observation**, **create notes from my screen** and **extract this table to Results.xlsx** work with temporary observations. Table export requires aligned accessible cells. The workbook is reopened and compared. Existing output files are protected.
* **Research this error** sends a fixed general topic for supported error categories to the existing research system. It does not put arbitrary screen text into a search query.
* **Repair visible error in main.py under C:\Projects\Example and run tests** requires screen and file grants plus explicit local project approval. A visible SyntaxError mentioning that file must agree with a reproducible missing colon. The source is backed up in the coding agent's checkpoint directory and checked before replacement. Python unittest discovery runs as the Windows user. Only approve trusted projects. Use Undo if needed. Other repairs use the established coding workflow.
* **Open Chrome, Calculator and File Explorer, then minimize Chrome** operates on existing windows too. The existing minimize command affects all windows of the named application.

## Phone

Open the paired NEXUS Remote desktop, then choose the circular Omnivision control. Read, OCR, pointer inspection and exact-label highlighting require the phone's Screen permission and the desktop's current Share screen grant. The phone's pointer question refers to the Windows cursor. The existing Agents page provides Operator status, pause, resume and cancel for supported remote missions. Remote missions retain the restricted app and metrics plan. Arbitrary desktop clicks, project changes and image uploads are not enabled by the observation endpoint.

## Compatibility

The perception layer reuses the [Mark LVIII](https://github.com/FatihMakes/Mark-LVIII) accessibility scanner and input primitives by FatihMakes, adapted for NEXUS. See LICENSE, UPSTREAM_TRACKING.md and About. Disable the omnivision feature flag to use the previous capture path. For coverage and exclusions read TEST_REPORT.md and KNOWN_LIMITATIONS.md.
