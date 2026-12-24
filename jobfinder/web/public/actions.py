"""Ações POST coesas do site público (SRP + OCP)."""
import time
from contextlib import closing

from jobfinder import accounts as acc
from jobfinder.infra.db import readonly
from jobfinder.web.public.pages import (
    page_account,
    page_job,
    page_login,
    page_recover,
    page_recovery_code,
    page_register,
)
from jobfinder.web.public.ui import Ctx, shell
from jobfinder.web.server import redirect, resp, safe_next


def handle_register(rt, form, ctx, ip, email, nxt, nick, cookie_fn):
    if not rt.accounts.register_ip.allow(ip):
        return (429, *page_register(ctx, "Muitos cadastros deste endereço. Tente mais tarde.", email, nxt, nick)[1:])
    if rt.turnstile and not rt.verify(rt.turnstile["secret"], form.get("cf-turnstile-response", ""), ip):
        return page_register(ctx, "Não conseguimos confirmar que você é uma pessoa. Tente de novo.", email, nxt, nick)
    if form.get("aceito") != "1":
        return page_register(ctx, "É preciso aceitar a política de privacidade.", email, nxt, nick)
    if not nick:
        return page_register(ctx, "Escolha um apelido público.", email, nxt, nick)
    try:
        user_id, code = rt.accounts.register(email, form.get("password", ""), nick)
    except acc.AccountError as exc:
        return page_register(ctx, str(exc), email, nxt, nick)
    token = rt.accounts.create_session(user_id)
    new_ctx = Ctx(rt.accounts, token, {"id": user_id, "email": email, "nickname": nick})
    status, ctype, body = page_recovery_code(new_ctx, code, "Conta criada!")
    return resp(status, ctype, body, cookie_fn(token))


def handle_login(rt, form, ctx, ip, email, nxt, cookie_fn):
    if not (rt.accounts.login_ip.check(ip) and rt.accounts.login_email.check(email)):
        return page_login(ctx, "Muitas tentativas. Aguarde alguns minutos e tente de novo.", email, nxt, 429)
    user_id = rt.accounts.authenticate(email, form.get("password", ""))
    if user_id is None:
        rt.accounts.login_ip.hit(ip)
        rt.accounts.login_email.hit(email)
        return page_login(ctx, "E-mail ou senha incorretos.", email, nxt, 401)
    return redirect(nxt, 303, cookie_fn(rt.accounts.create_session(user_id)))


def handle_recover(rt, form, ctx, ip, email, cookie_fn):
    if not (rt.accounts.recover_ip.check(ip) and rt.accounts.recover_email.check(email)):
        return resp(429, "text/html; charset=utf-8", page_recover(ctx, "Muitas tentativas. Tente mais tarde.", email)[2])
    try:
        result = rt.accounts.recover(email, form.get("code", ""), form.get("password", ""))
    except acc.AccountError as exc:
        return page_recover(ctx, str(exc), email)
    if result is None:
        rt.accounts.recover_ip.hit(ip)
        rt.accounts.recover_email.hit(email)
        return page_recover(ctx, "E-mail ou código de recuperação incorretos.", email)
    user_id, code = result
    token = rt.accounts.create_session(user_id)
    status, ctype, body = page_recovery_code(Ctx(rt.accounts, token, {"id": user_id, "email": email}), code, "Senha redefinida")
    return resp(status, ctype, body, cookie_fn(token))


def handle_logout(rt, ctx, cookie_fn):
    rt.accounts.end_session(ctx.token)
    return redirect("/", 303, cookie_fn("", clear=True))


def handle_delete_account(rt, form, ctx, cookie_fn):
    if not rt.accounts.delete_user(ctx.user["id"], form.get("password", "")):
        body = '<article class="prose"><h1>Senha incorreta</h1><p>A conta não foi excluída.</p><p><a href="/conta">Voltar</a></p></article>'
        return resp(403, "text/html; charset=utf-8", shell("Senha incorreta", body, ctx))
    body = '<article class="prose"><h1>Conta excluída</h1><p>Sua conta e todo o seu histórico foram apagados.</p><p><a href="/">Voltar às vagas</a></p></article>'
    return resp(200, "text/html; charset=utf-8", shell("Conta excluída", body, Ctx(rt.accounts)), cookie_fn("", clear=True))


def handle_nickname(rt, ctx, nick):
    try:
        rt.accounts.set_nickname(ctx.user["id"], nick)
    except acc.AccountError as exc:
        with closing(readonly(rt.db_path)) as db:
            return (400, *page_account(db, ctx, {}, time.time(), str(exc))[1:])
    return redirect("/conta")


def handle_comment_action(rt, path, form, ctx):
    cid = path.split("/")[2]
    if cid.isdigit() and len(cid) < 12:
        if path.endswith("/excluir"):
            rt.accounts.delete_comment(ctx.user["id"], int(cid))
        elif rt.accounts.report_hour.allow(ctx.user["id"]):
            rt.accounts.report_comment(ctx.user["id"], int(cid), form.get("motivo", ""))
    return redirect(safe_next(form.get("next")) if form.get("next") else "/")


def handle_job_comment(rt, job_id, form, ctx):
    with closing(readonly(rt.db_path)) as db:
        row = db.execute("SELECT id,title,company FROM postings WHERE id=?", (int(job_id),)).fetchone()
        if row is None:
            return resp(404, "text/plain; charset=utf-8", "Not found")
        try:
            rt.accounts.add_comment(ctx.user["id"], dict(row), form.get("body", ""))
        except acc.AccountError as exc:
            _, ctype, body = page_job(db, int(job_id), time.time(), ctx, rt.accounts.visit(ctx.user["id"], int(job_id)), str(exc))
            return resp(400, ctype, body)
    return redirect(f"/vaga/{int(job_id)}#comentarios")


def handle_job_applied(rt, job_id, form, ctx):
    rt.accounts.set_applied(ctx.user["id"], int(job_id), form.get("marcar") == "1")
    return redirect(f"/vaga/{int(job_id)}")


def route_post(rt, path, form, ctx, ip, cookie_fn):
    """Despacha ações POST públicas e autenticadas."""
    email = (form.get("email") or "").strip().lower()[:254]
    nxt = safe_next(form.get("next"))
    nick = " ".join((form.get("nickname") or "").split())[:40]
    if path == "/cadastro":
        return handle_register(rt, form, ctx, ip, email, nxt, nick, cookie_fn)
    if path == "/entrar":
        return handle_login(rt, form, ctx, ip, email, nxt, cookie_fn)
    if path == "/recuperar":
        return handle_recover(rt, form, ctx, ip, email, cookie_fn)
    if not ctx.user:
        return redirect("/entrar")
    if path == "/sair":
        return handle_logout(rt, ctx, cookie_fn)
    if path == "/conta/excluir":
        return handle_delete_account(rt, form, ctx, cookie_fn)
    if path == "/conta/apelido":
        return handle_nickname(rt, ctx, nick)
    if path.startswith("/comentario/"):
        return handle_comment_action(rt, path, form, ctx)
    job_id = path.split("/")[2]
    if path.endswith("/comentar") and job_id.isdigit():
        return handle_job_comment(rt, job_id, form, ctx)
    if job_id.isdigit():
        return handle_job_applied(rt, job_id, form, ctx)
    return resp(404, "text/plain; charset=utf-8", "Not found")
