import argparse, sys, tempfile, threading, sqlite3
from pathlib import Path
from http.server import ThreadingHTTPServer
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_site import seed
import publicsite
from playwright.sync_api import sync_playwright
parser = argparse.ArgumentParser(description="Local visual/interaction smoke test (synthetic data only)")
parser.add_argument("--output", default="visual-check")
parser.add_argument("--chromium", help="Optional existing Chromium binary")
args = parser.parse_args()
output = Path(args.output)
output.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as d:
    db=str(Path(d)/"test.sqlite3"); users=str(Path(d)/"users.sqlite3")
    seed(db)
    con=sqlite3.connect(db)
    # Presentation-only synthetic names, no live catalog or production accounts.
    for ext,title,company in [('1','Engenheiro de Dados Sênior','Nuvem Digital'),('2','Senior Software Engineer · .NET','Arco Tecnologia'),('3','AI Architect','Horizonte Labs'),('5','Mobile Developer Jr','Mobi Studio')]:
        con.execute('UPDATE postings SET title=?, company=? WHERE ext_id=?',(title,company,ext))
    con.commit()
    job=con.execute('SELECT id FROM postings WHERE ext_id=1').fetchone()[0]
    con.close()
    srv=ThreadingHTTPServer(("127.0.0.1",0),publicsite.handler(db,users_db=users,secure_cookies=False,per_minute=1000))
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    base=f'http://127.0.0.1:{srv.server_port}'
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=args.chromium, headless=True)
        for kind, viewport, scheme in [('desktop',{'width':1440,'height':1000},'light'),('mobile',{'width':390,'height':844},'light'),('dark',{'width':1440,'height':1000},'dark'),('mobile-dark',{'width':390,'height':844},'dark')]:
            page=browser.new_page(viewport=viewport,color_scheme=scheme)
            errors=[]
            page.on('pageerror',lambda err: errors.append(str(err)))
            for path,name in [('/','home'),('/empresas','companies'),(f'/vaga/{job}','detail'),('/sobre-mim','author'),('/entrar','login'),('/cadastro','register'),('/recuperar','recover'),('/sobre','about'),('/privacidade','privacy')]:
                result=page.goto(base+path,wait_until='networkidle')
                assert result.status==200,(kind,path,result.status)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),(kind,path,page.evaluate('document.documentElement.scrollWidth'))
                if name in ['home','companies','detail','author','login','register']:
                    page.screenshot(path=str(output / f'{kind}-{name}.png'),full_page=True)
            page.goto(base+'/')
            assert page.locator('aside.sidebar details.filters').evaluate('(el) => el.open')
            assert not page.locator('details.hero-overview').evaluate('(el) => el.open')
            page.click('details.hero-overview summary')
            assert page.locator('details.hero-overview').evaluate('(el) => el.open')
            assert page.locator('input[name="q"]').is_visible()
            page.click('details.hero-overview summary')
            assert not page.locator('details.hero-overview').evaluate('(el) => el.open')
            page.select_option('select[name="familia"]','ai_ml')
            page.click('button.filter-apply')
            assert 'familia=ai_ml' in page.url and page.locator('.count').inner_text()=='1 resultado',page.url
            page.goto(base+'/')
            page.select_option('select[name="ordem"]','empresa')
            page.click('button.sort-apply')
            assert 'ordem=empresa' in page.url
            page.goto(base+'/')
            page.fill('input[name="q"]','senior dados');page.click('.hero-search button')
            assert page.locator('.count').inner_text()=='1 resultado'
            page.goto(base+'/cadastro')
            page.fill('input[name=email]',f'{kind}@local.test')
            page.fill('input[name=password]','z4m8Qa')
            page.fill('input[name=nickname]',f'Teste{kind}')
            page.check('input[name=aceito]')
            page.click('.form button')
            assert page.locator('.code').count()==1
            page.goto(base+'/conta')
            assert page.locator('h1').inner_text()=='Minha conta'
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.screenshot(path=str(output / f'{kind}-account.png'),full_page=True)
            assert not errors,errors
            page.close()
            print('PASS',kind,flush=True)
        browser.close()
    srv.shutdown()
