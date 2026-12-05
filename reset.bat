@echo off
REM Clears the saved pet position (use if the pet ends up off-screen after a monitor change).
python -c "import json,os;p=os.path.join(os.environ['APPDATA'],'MoiPet','settings.json');d=json.load(open(p)) if os.path.exists(p) else {};d.setdefault('pet',{})['position']=None;json.dump(d,open(p,'w'),indent=2);print('Position reset.')"
pause
