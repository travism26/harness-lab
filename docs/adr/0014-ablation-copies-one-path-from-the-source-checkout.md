# The ablation pair keeps the start commit's bytes and copies one path only to fill a gap

The Bench compares Setups, and a Setup cannot name an instruction directory. To ask whether one skill or instruction file helps, the ablation pair (`--replay --ablate PATH`) toggles one relative path in the scratch checkout: present on the with arm, absent on the without arm.

The with arm keeps the start commit's bytes when that commit already has the path. Only when the start commit lacks the path does the with arm receive a copy from the checkout that contains the Bench module (symlinks inside a directory stay symlinks). The without arm has the path removed whenever the with arm has it. The rule is per case. A case with the path in neither tree, a symlinked path, or an unsafe path is refused before any clone.

Rejected:

- **A directory field on the Setup.** It swaps a whole instruction tree, so the pair would change many files at once and the Setup id would stop naming one Setup.
- **Always overwriting with the source checkout's bytes.** It replaces what the case really started with, so the with arm is no longer the case as recorded and the difference mixes two changes.
- **Delete-only.** It cannot ablate a skill that landed after a case's start commit, which is the case for the committed Bench cases and the workflow skill.
