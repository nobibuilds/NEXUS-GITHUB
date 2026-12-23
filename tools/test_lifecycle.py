"""Run separately with python -m tools.test_lifecycle to isolate QApplication."""
def check():
    import os,tempfile
    from pathlib import Path
    os.environ["QT_QPA_PLATFORM"]="offscreen"
    from memory import config_manager as cfg, memory_manager as mm
    from core.tasks import desktop as tasks
    from core.routines import desktop as schedules
    from PyQt6.QtCore import QTimer
    with tempfile.TemporaryDirectory() as root:
        folder=Path(root)
        cfg.CONFIG_DIR=folder
        cfg.CONFIG_FILE=folder/"api_keys.json"
        mm.MEMORY_PATH=folder/"facts.json"
        schedules._BASE=tasks._BASE=folder
        import main
        class Session(main.JarvisUI):
            def __init__(self,*a):
                super().__init__(*a)
                QTimer.singleShot(1200,self.request_quit)
        main.JarvisUI=Session
        exits=[]
        main._exit_process=exits.append
        main.main()
        assert exits==[0]
        assert not tasks.engine()._thread.is_alive()
        assert not schedules.engine()._thread.is_alive()
        print("PASS main entry and Qt quit: both schedulers joined before process exit")


if __name__ == "__main__":
    check()
