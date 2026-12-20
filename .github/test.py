from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copytree,ignore_patterns
import subprocess,sys
check=Path(__file__).with_name("check.py")
with TemporaryDirectory() as d:
    path=Path(d)/"site"
    copytree(sys.argv[1],path,ignore=ignore_patterns('.git'),symlinks=True)
    page=path/"index.html"
    if page.is_symlink():sys.exit("Invalid test input")
    body=page.read_text(encoding='utf8')
    for fragment,expected in [
      ('<a href="/missing-qa-page.html">demo</a>',"missing internal path"),
      ('<a href="#missing-qa-fragment">demo</a>',"missing fragment"),
      ('<script>const = 4;</script>',"JavaScript syntax"),
      ('<p>sb_'+'secret_'+'x'*20+'</p>',"possible credential"),
      ('<div id="qa"></div><p id="qa"></p>',"duplicate ID")]:
        page.write_text(body.replace('</body>',fragment+'</body>'),encoding='utf8')
        r=subprocess.run([sys.executable,str(check),str(path)],capture_output=True,text=True)
        if not r.returncode or expected not in r.stderr:sys.exit("Regression: "+expected)
        print("Blocked:",expected)
