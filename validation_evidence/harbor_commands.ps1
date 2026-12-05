# Harbor 0.25.x nop & oracle validation commands (PowerShell)
harbor run -p harbor_tasks/click-choice-suggest-closest -a nop -k 1 -o validation_evidence/harbor_runs/click-choice-suggest-closest_nop --no-delete -y
harbor run -p harbor_tasks/click-choice-suggest-closest -a oracle -k 1 -o validation_evidence/harbor_runs/click-choice-suggest-closest_oracle --no-delete -y
harbor run -p harbor_tasks/click-group-command-aliases -a nop -k 1 -o validation_evidence/harbor_runs/click-group-command-aliases_nop --no-delete -y
harbor run -p harbor_tasks/click-group-command-aliases -a oracle -k 1 -o validation_evidence/harbor_runs/click-group-command-aliases_oracle --no-delete -y
harbor run -p harbor_tasks/click-number-range-step -a nop -k 1 -o validation_evidence/harbor_runs/click-number-range-step_nop --no-delete -y
harbor run -p harbor_tasks/click-number-range-step -a oracle -k 1 -o validation_evidence/harbor_runs/click-number-range-step_oracle --no-delete -y
harbor run -p harbor_tasks/click-option-help-section-grouping -a nop -k 1 -o validation_evidence/harbor_runs/click-option-help-section-grouping_nop --no-delete -y
harbor run -p harbor_tasks/click-option-help-section-grouping -a oracle -k 1 -o validation_evidence/harbor_runs/click-option-help-section-grouping_oracle --no-delete -y
harbor run -p harbor_tasks/click-option-mutual-exclusion -a nop -k 1 -o validation_evidence/harbor_runs/click-option-mutual-exclusion_nop --no-delete -y
harbor run -p harbor_tasks/click-option-mutual-exclusion -a oracle -k 1 -o validation_evidence/harbor_runs/click-option-mutual-exclusion_oracle --no-delete -y
harbor run -p harbor_tasks/click-prompt-max-retries -a nop -k 1 -o validation_evidence/harbor_runs/click-prompt-max-retries_nop --no-delete -y
harbor run -p harbor_tasks/click-prompt-max-retries -a oracle -k 1 -o validation_evidence/harbor_runs/click-prompt-max-retries_oracle --no-delete -y
