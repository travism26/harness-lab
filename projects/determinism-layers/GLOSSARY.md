# determinism-layers

A guide to seven layers that make agent output more predictable, with a check on its structure. Lab-wide terms (Project, Ticket and the rest) are in the [root glossary](../../GLOSSARY.md).

## Language

**Layer**:
One of the seven groups of techniques the guide covers, numbered from codebase shape (1) to agent judgment (7). Each has one page.
_Avoid_: Level, tier, stage

**Tag**:
The marker at the start of a claim that says where the claim comes from: `[said]`, `[skill]`, `[doc]`, `[inference]` or `[lab]`.
_Avoid_: Label, category, citation

**Source row**:
One line of `sources.md`: a page the guide may cite, with its URL, the date it was opened, its kind, and how much of it was read.
_Avoid_: Reference, footnote, bibliography entry

**Defect corpus**:
The fixed list of planted defects a proof is measured on, committed before the step it measures. Each defect is a Control or a Target.
_Avoid_: Test set, benchmark, sample

**Control**:
A planted defect the existing checks are expected to catch, both before and after the step. A missed Control means the measurement is wrong or the step broke something.
_Avoid_: Baseline, sanity check

**Target**:
A planted defect the existing checks are expected to miss before the step. Catching one after the step is the gain a proof looks for.
_Avoid_: Goal, objective

**Success rule**:
The conditions, fixed before a proof is built, that decide whether its step paid off.
_Avoid_: Threshold, acceptance criteria, pass mark
