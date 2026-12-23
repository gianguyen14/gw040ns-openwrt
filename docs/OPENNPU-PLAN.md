# A free firmware for the EN7523 NPU: plan and provenance rules

Status: **plan only**. There is no firmware code here. The technical and licence points
are our reading, not legal advice.

## 1. Is it worth it?

Not needed for v1.3.0. The only free firmware tried on this chip pair so far is slower than the
CPU (`NPU-EXTERNAL-SOURCES.md`). WED for LAN to Wi-Fi needs no NPU firmware. So the
order is: WED on hardware, then the NPU with the owner's own vendor firmware to learn
what there is to gain, then decide about a firmware of our own.

The name OpenNPU is in use (GPL-2.0, sirherobrine23.com.br/airoha/OpenNPU). A project
of our own needs another name, or should be a contribution to that one.

## 2. What may be used

| material | risk | rule |
|---|---|---|
| GPL drivers (`airoha_all`, mainline) | low | with licence and attribution |
| register addresses, message formats, command numbers | low | as facts, in our own words, with the source named |
| RV32 code written from a specification | low | author states what they have seen |
| disassembly turned into C, copied tables or constants without a function | high | not accepted |
| vendor firmware files, also in git history | high | never committed |
| leaked SDK or documents under NDA | very high | not opened, not linked |
| OpenNPU, ClankerNPU sources | medium | GPL-2.0, but they say they come from an analysis of the vendor firmware: taking code takes that question along. Facts only |

Interoperability is a common ground for an analysis like ours, but what it allows
differs by country. A lawyer should look at it before a firmware is published.

## 3. Who may write what

Whoever has read the vendor firmware writes the specification and does not write firmware code.
Everyone who worked on this repository's NPU driver, on the specification or on the NPU notes
of the twin has been in contact with that analysis. None of them can be the clean side, and
passing the work from one to another does not change that.

1. **Specification:** what the hardware and the host need to see. Allowed: addresses, bit
   fields, message layouts, order of events, timing. Not allowed: listings, pseudocode that
   follows the vendor's control flow, internal names, data tables, strings. The
   present `NPU-PROTOCOL-SPEC.md` does **not** meet this (it has firmware addresses, strings
   and function names) and must not be given to an implementer. `NPU-HOST-INTERFACE.md` is a first
   draft of the functional part.
2. **Check:** a second person removes what is expression and not function, and signs off the text.
3. **Implementation:** a person, or an isolated setup, that has never had access to the
   firmware, the disassembly, this repository's analysis or OpenNPU. Input is the
   checked specification and public documents. Questions and answers go through the checker
   and are kept.
4. **Audit:** history, licences and similarity to the vendor's binary, before anything is published.

An AI tool that had the disassembly in its context counts as exposed. A fresh one counts as
clean only if its input is recorded; what is in its training data cannot be shown, and
the record must say so.

## 4. Record for every file

`PROVENANCE.md`: author, date, specification version used, other sources with licence, what
the author has seen of the vendor's code ("nothing" or what), AI tools used. No entry, no merge.

## 5. Stages

| stage | done when | needs |
|---|---|---|
| 0 | the specification is split into analysis notes and a checked functional part | nothing |
| 1 | an own test program boots on a synthetic NPU in the twin: ready marker, mailbox | own register model, no vendor code |
| 2 | the same on the device, for all four cores | owner's approval, RAM boot, serial console |
| 3 | RX ring to host ring, no reordering; every frame counted | stage 2 |
| 4 | block ack window, BAR, station removal, reset | stage 3 |
| 5 | faster than the CPU path in an A/B run | without this it is not shipped |

Layout, if it starts: `LICENSE` (GPL-2.0-only), `README.md`, `PROVENANCE.md`,
`docs/{architecture,registers,abi}.md`, `firmware/{core,mailbox,dma,wifi_rx}`, `drivers`,
`tests`, `tools`. A public repository and its name are the owner's decision.
