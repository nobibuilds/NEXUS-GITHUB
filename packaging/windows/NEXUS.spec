# Run from the project root via Build-Windows.ps1.
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, copy_metadata, collect_data_files

root = Path(SPECPATH).parents[1]
names = """automation_status background_monitor background_tasks browser_control code_helper
computer_control computer_settings desktop_context desktop_workflow desktop dev_agent
file_controller file_processor flight_finder game_updater image_objects open_app proactive
notepad_document operator_control operator_download operator_output operator_probe
productivity project_workspace reminder routines screen_processor system_monitor
video_player weather_report web_search window_control youtube_video""".split()
files = ['LICENSE','core/prompt.txt','core/face_model.obj','core/windows_wake.ps1','core/omni_ocr.ps1',
         'config/nexus.ico','locales/en.json','plugins/__init__.py','plugins/_template.py',
         'dashboard/static/app.html','dashboard/static/login.html','dashboard/static/crypto-js.min.js']
files += ['models/face/'+name for name in ('face_detection_yunet_2023mar.onnx',
          'face_recognition_sface_2021dec_int8.onnx','LICENSE-SFace-Apache-2.0.txt',
          'LICENSE-YuNet-MIT.txt','NOTICE.md')]
# NEXUS Voice Lock: speaker-verification model, impostor cohort, licences.
# (Never the owner's profile: that lives in config/voicelock/ on the PC.)
files += ['models/voicelock/'+name for name in ('wespeaker_en_voxceleb_resnet34_LM.onnx',
          'cohort_wespeaker_resnet34_LM.npy','NOTICE.md')]
files += [f'agents/{name}.md' for name in 'coding desktop files general productivity projects researcher system'.split()]
files += [f'actions/{name}.py' for name in names]
data = [(str(root/file), str(Path(file).parent)) for file in files]
data += [(str(root/'packaging/windows/settings.example.json'),'config')]
# NEXUS Remote phone app (served to the phone by remote/server.py)
data += [(str(p), str(p.parent.relative_to(root))) for p in (root/'remote'/'static').rglob('*') if p.is_file()]
hidden = ['actions.'+n for n in names] + ['cv2','pyautogui','pyperclip','pygetwindow',
          'win32timezone','win32com.client','pywinauto.controls.uia_controls','wmi',
          'pythoncom','comtypes.client','pycaw.pycaw','sounddevice','_cffi_backend','qrcode',
          'PyQt6.QtTest','PyQt6.QtMultimedia','PyQt6.QtMultimediaWidgets','plugins','openpyxl',
          'gui.omnivision_page','core.omni_tools','core.visual_repair','gui.windows_setup','core.branding','core.omnivision','core.omni_pixels','win32gui','win32process','core.product_check','win32com.shell.shell','pypdf','pptx','yt_dlp','google_auth_oauthlib.flow','googleapiclient.discovery']
hidden += ['providers.'+p.stem for p in (root/'providers').glob('*.py') if not p.stem.startswith('_')]
hidden += collect_submodules('ddgs')
hidden += ['core.voice']
# NEXUS Remote: imported lazily, so list it for the analyser.
hidden += collect_submodules('remote') + collect_submodules('uvicorn') + ['gui.remote_page', 'send2trash']
# NEXUS Voice Lock (speaker verification on onnxruntime).
hidden += collect_submodules('core.voicelock') + ['gui.voicelock_page', 'onnxruntime']
# Automatic research and the execution ledger (imported lazily), report export.
hidden += collect_submodules('core.research') + ['core.execution', 'docx', 'reportlab', 'reportlab.platypus']
for pkg in ('google-genai','google-auth','google-api-python-client','playwright','sounddevice','yt-dlp','ddgs'):
    data += copy_metadata(pkg)
data += collect_data_files('googleapiclient',includes=['discovery_cache/documents/calendar.v3.json','discovery_cache/documents/gmail.v1.json'])
a = Analysis([str(root/'windows_product.py')], pathex=[str(root)], datas=data,
             hiddenimports=hidden, excludes=['mediapipe','torch','tkinter.test','pytest','IPython',
             'providers._tests','tinytuya','sgp4','paho','pip','PySide6','PyQt5'])
# The discovery hook includes hundreds of unused services. Only these two are used.
a.datas = [item for item in a.datas if 'googleapiclient' not in item[0] or
           Path(item[0]).name in ('calendar.v3.json', 'gmail.v1.json')]
pyz = PYZ(a.pure)
exe = EXE(pyz,a.scripts,[],exclude_binaries=True,name='NEXUS',console=False,upx=False,
          icon=str(root/'config/nexus.ico'),version=str(root/'packaging/windows/version.txt'))
coll = COLLECT(exe,a.binaries,a.datas,name='NEXUS',upx=False)
