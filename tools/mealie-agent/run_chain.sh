#!/bin/sh
# Rerun row 3, then the baseline, then put the row 3 prompt back.
PY=../../.venv/Scripts/python
$PY loop.py --label "row 3: candidate build prompt, qwen3.5:4b" || exit 1
$PY mealie_api.py reset-prompt recipes.build-recipe || exit 1
$PY loop.py --label "baseline: default prompts, qwen3.5:4b" || exit 1
$PY mealie_api.py push-prompt recipes.build-recipe prompts/build-recipe.txt
