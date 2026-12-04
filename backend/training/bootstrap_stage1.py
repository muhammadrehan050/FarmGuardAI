from .train_stage1_health import MODEL_PATH, META_PATH, main

if __name__ == '__main__':
    if not MODEL_PATH.exists() or not META_PATH.exists():
        main()
