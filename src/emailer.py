"""邮件推送层：QQ 邮箱 SMTP 发送周报（正文 HTML + Markdown 附件）。"""
import smtplib
import ssl
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

from .garmin_fetch import load_config


def markdown_to_html(md: str) -> str:
    """极简 Markdown→HTML（够用即可，不引入大依赖）。"""
    import html as _html

    lines = md.splitlines()
    out = []
    in_list = False

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for line in lines:
        line = _html.escape(line)
        if line.startswith("# "):
            close_list(); out.append(f"<h1>{line[2:]}</h1>")
        elif line.startswith("## "):
            close_list(); out.append(f"<h2>{line[3:]}</h2>")
        elif line.startswith("### "):
            close_list(); out.append(f"<h3>{line[4:]}</h3>")
        elif line.startswith("- "):
            if not in_list:
                out.append("<ul>"); in_list = True
            out.append(f"<li>{line[2:]}</li>")
        elif line.startswith("> "):
            close_list(); out.append(f"<blockquote>{line[2:]}</blockquote>")
        elif line.strip() == "---":
            close_list(); out.append("<hr/>")
        elif line.strip() == "":
            close_list()
        else:
            close_list(); out.append(f"<p>{line}</p>")
    close_list()
    return "".join(out)


def send_report(subject: str, markdown: str, markdown_attachment_name: str = "weekly_report.md"):
    cfg = load_config()["email"]
    msg = MIMEMultipart()
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = formataddr(("Garmin健康周报", cfg["sender"]))
    msg["To"] = cfg["recipient"]

    html = markdown_to_html(markdown)
    body = MIMEText(
        f"<html><body style='font-family:sans-serif;line-height:1.6'>{html}</body></html>",
        "html", "utf-8",
    )
    msg.attach(body)

    attach = MIMEText(markdown, "plain", "utf-8")
    attach.add_header("Content-Disposition", "attachment",
                      filename=("utf-8", "", markdown_attachment_name))
    msg.attach(attach)

    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL(cfg["smtp_host"], cfg["smtp_port"], context=ctx, timeout=60) as server:
        server.login(cfg["sender"], cfg["auth_code"])
        server.sendmail(cfg["sender"], [cfg["recipient"]], msg.as_string())
    print("[ok] 邮件已发送到", cfg["recipient"])
