"""Deprecated alias retained for old Docker/scripts.

It now bootstraps the committee-compliant Stage-1 model, not a direct disease model.
"""
from .train_stage1_health import MODEL_PATH, META_PATH, main

if __name__ == '__main__':
    if not MODEL_PATH.exists() or not META_PATH.exists():
        main()
    else:
        print('Stage-1 model already present:', MODEL_PATH)
