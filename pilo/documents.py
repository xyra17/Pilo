"""User-supplied files only. Uploaded bytes are temporary and never attached to a saved turn."""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timedelta
from email import policy
from email.message import EmailMessage
from pathlib import Path
from typing import Literal
from xml.sax.saxutils import escape

from fastapi import APIRouter, Form, HTTPException, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import Field

from . import actor, speech
from .persona.language import SCENES
from .store import Strict, check, encode, stamp, uid

ROOT = Path(__file__).resolve().parent.parent
VISION = ROOT / "build/pilo-vision"
FFMPEG = Path(os.getenv("PILO_FFMPEG") or shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg")
ASR_DIR = Path(os.environ.get("PILO_WHISPER_DIR", Path.home() / ".local/share/codex-local-audio"))
MIME = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "txt": "text/plain",
    "md": "text/markdown",
    "eml": "message/rfc822",
    "ics": "text/calendar",
}
UPLOAD_LIMIT = 15 * 1024 * 1024


class Document(Strict):
    title: str = Field(min_length=1, max_length=120, pattern=r"^[^\x00-\x1f\x7f]+$")
    format: Literal["pdf", "docx", "xlsx", "pptx", "eml", "md", "txt", "ics"]
    text: str = Field(min_length=1, max_length=100000)
    start: datetime | None = None
    minutes: int = Field(30, ge=1, le=1440)
    to: str = Field("", max_length=254, pattern=r"^[^\x00-\x1f\x7f]*$")


def check_archive(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = z.infolist()
        check(
            0 < len(files) <= 2500 and sum(x.file_size for x in files) < 70 * 1024**2, "文档解压后过大", 413
        )
        check(all(not x.flag_bits & 1 for x in files), "请先移除文件密码", 422)
        check(not any("vbaproject.bin" in x.filename.lower() for x in files), "无法处理启用了宏的文件", 422)


def detect_image(data):
    check(VISION.is_file(), "这台 Mac 还没有安装文字识别组件", 503)
    check(
        data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"RIFF")) or data[4:8] == b"ftyp",
        "图片格式不受支持",
        422,
    )
    with tempfile.TemporaryDirectory(prefix="pilo-ocr-") as folder:
        img = Path(folder) / "image"
        img.write_bytes(data)
        p = subprocess.run([str(VISION), str(img)], capture_output=True, check=False, timeout=40)
        check(not p.returncode, "无法识别这张图片，请使用更小、更清晰的截图", 422)
        return p.stdout.decode()


def extract(name, data):
    ext = Path(name).suffix.lower()
    file = io.BytesIO(data)
    if ext in (".docx", ".xlsx", ".pptx"):
        check_archive(data)
    if ext == ".docx":
        from docx import Document as Docx

        doc = Docx(file)
        value = "\n".join(
            [p.text for p in doc.paragraphs]
            + ["\t".join(c.text for c in row.cells) for table in doc.tables for row in table.rows]
        )
    elif ext == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(file, data_only=True, read_only=True, keep_links=False)
        lines = []
        try:
            for sheet in book.worksheets[:20]:
                lines.append(sheet.title)
                for row in sheet.iter_rows(
                    max_row=min(sheet.max_row or 5000, 5000),
                    max_col=min(sheet.max_column or 80, 80),
                    values_only=True,
                ):
                    parts = [str(v) if v is not None else "" for v in row]
                    if any(parts):
                        lines.append("\t".join(parts).rstrip())
                    if len(lines) > 5000:
                        break
        finally:
            book.close()
        value = "\n".join(lines)
    elif ext == ".pptx":
        from pptx import Presentation

        doc = Presentation(file)
        value = "\n".join(s.text for slide in doc.slides for s in slide.shapes if s.has_text_frame)
    elif ext == ".pdf":
        from pypdf import PdfReader

        pdf = PdfReader(file)
        check(not pdf.is_encrypted, "请先移除 PDF 的密码", 422)
        check(len(pdf.pages) <= 200, "PDF 超过 200 页，请分开添加", 413)
        parts = []
        for page in pdf.pages:
            parts.append(page.extract_text() or "")
            if sum(map(len, parts)) > 60000:
                break
        value = "\n".join(parts)
    elif ext in (".jpg", ".jpeg", ".png", ".webp", ".heic"):
        value = detect_image(data)
    elif ext == ".eml":
        from email.parser import BytesParser

        from .mac import classify_mail

        letter = BytesParser(policy=policy.default).parsebytes(data)
        part = letter.get_body(preferencelist=("plain", "html"))
        check(part, "没有可读的邮件正文", 422)
        value = part.get_content()
        if part.get_content_type() == "text/html":
            from bs4 import BeautifulSoup

            value = BeautifulSoup(value, "html.parser").get_text("\n", strip=True)
        subject = str(letter.get("Subject", "无主题"))
        sender = str(letter.get("From", "未注明"))
        value = f"主题　{subject}\n发件人　{sender}\n参考分类　{classify_mail(subject, value)}\n\n" + value
    elif ext == ".ics":
        from icalendar import Calendar

        cal = Calendar.from_ical(data)
        value = "\n".join(
            f"{v.decoded('DTSTART')}  {v.get('SUMMARY', '')}  {v.get('DESCRIPTION', '')}"
            for v in cal.walk("VEVENT")
        )
    elif ext == ".html":
        from bs4 import BeautifulSoup

        value = BeautifulSoup(data, "html.parser").get_text("\n", strip=True)
    elif ext in (
        ".txt",
        ".md",
        ".log",
        ".csv",
        ".tsv",
        ".json",
        ".yaml",
        ".yml",
        ".py",
        ".js",
        ".ts",
        ".tsx",
        ".jsx",
        ".go",
        ".rs",
        ".swift",
        ".css",
        ".sql",
        ".java",
        ".sh",
        ".toml",
        ".rtf",
        ".srt",
    ):
        try:
            value = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            value = data.decode("gb18030")
        check("\0" not in value, "请使用纯文本文件", 422)
    else:
        raise HTTPException(415, "支持文本、PDF、Word、Excel、PPT、图片、邮件和日历文件")
    value = value.strip()
    check(value, "没有提取到文字。扫描页可以截成图片后再试。", 422)
    return {"name": Path(name).name[:220], "text": value[:60000], "truncated": len(value) > 60000}


def clean(text):
    return re.sub(r"\x00|[\x01-\x08\x0b\x0c\x0e-\x1f]", "", text)


def plain(line):
    return re.sub(
        r"\*\*(.+?)\*\*|__([^_]+)__|\x60([^\x60]+)\x60",
        lambda m: next(v for v in m.groups() if v is not None),
        line,
    )


def sheet_rows(text):
    for line in text.splitlines():
        if not line.strip():
            continue
        cols = line.strip().strip("|").split("|") if line.count("|") >= 2 else line.split("\t")
        if all(re.fullmatch(r"\s*:?-{2,}:?\s*", c) for c in cols):
            continue
        yield [plain(c.strip())[:32700] for c in cols[:64]]


def render(doc: Document):
    buf = io.BytesIO()
    title = clean(doc.title)
    text = clean(doc.text)
    lines = text.splitlines()
    if doc.format in ("md", "txt"):
        return text.encode()
    if doc.format == "docx":
        from docx import Document as Docx
        from docx.oxml.ns import qn
        from docx.shared import Inches, Pt, RGBColor

        d = Docx()
        sec = d.sections[0]
        sec.top_margin = sec.bottom_margin = Inches(0.78)
        sec.left_margin = sec.right_margin = Inches(0.9)
        base = d.styles["Normal"]
        base.font.name = "Arial"
        base.element.rPr.rFonts.set(qn("w:eastAsia"), "PingFang SC")
        base.font.size = Pt(11)
        base.font.color.rgb = RGBColor.from_string("2A2D43")
        base.paragraph_format.line_spacing = 1.45
        d.add_heading(title, 0)
        for line in lines:
            if not line.strip():
                continue
            if m := re.match(r"^(#{1,4})\s+(.+)", line):
                d.add_heading(plain(m[2]), min(len(m[1]), 3))
            elif line.startswith(("- ", "* ")):
                d.add_paragraph(plain(line[2:]), "List Bullet")
            else:
                p = d.add_paragraph()
                for part in re.split(r"(\*\*.+?\*\*)", line):
                    p.add_run(plain(part)).bold = part.startswith("**")
        d.core_properties.title = title
        d.save(buf)
    elif doc.format == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        book = Workbook()
        sheet = book.active
        sheet.title = "Pilo"
        sizes = {}
        for i, row in enumerate(sheet_rows(text), 1):
            for j, v in enumerate(row, 1):
                cell = sheet.cell(i, j)
                cell.value = v
                cell.data_type = "s"  # untrusted cells are always literal strings
                cell.font = Font(
                    name="PingFang SC", size=11, bold=i == 1, color="FFFFFF" if i == 1 else "33354F"
                )
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                if i == 1 or i % 2:
                    cell.fill = PatternFill("solid", fgColor="7062C8" if i == 1 else "F3F2FB")
                sizes[j] = max(sizes.get(j, 0), len(v) * 1.6 + 4)
            sheet.row_dimensions[i].height = min(320, 25 + 17 * max([len(v) // 28 for v in row] or [0]))
        for col, n in sizes.items():
            sheet.column_dimensions[get_column_letter(col)].width = min(max(n, 15), 64)
        sheet.freeze_panes = "A2"
        book.save(buf)
    elif doc.format == "pptx":
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.util import Inches, Pt

        ppt = Presentation()
        ppt.slide_width, ppt.slide_height = Inches(13.333), Inches(7.5)
        groups = []
        heading = title
        body = []
        for line in lines:
            line = plain(line.strip())
            if not line:
                continue
            if line.startswith("#"):
                if body:
                    groups.append((heading, body))
                    body = []
                heading = line.lstrip("# ")[:48] or title
                continue
            for pos in range(0, len(line), 61):
                part = line[pos : pos + 61]
                if len(body) >= 5 or sum(map(len, body)) + len(part) > 200:
                    groups.append((heading, body))
                    body = []
                body.append(part)
        if body or not groups:
            groups.append((heading, body))
        check(len(groups) <= 100, "演示文稿超过 100 页，请分段导出", 413)
        for n, (heading, body) in enumerate(groups, 1):
            slide = ppt.slides.add_slide(ppt.slide_layouts[6])
            bg = slide.background.fill
            bg.solid()
            bg.fore_color.rgb = RGBColor.from_string("F7F7FD")

            def box(x, y, w, h, value, size, color, bold=False, *, slide=slide):
                tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
                frame = tb.text_frame
                frame.word_wrap = True
                frame.text = value
                for p in frame.paragraphs:
                    p.font.name = "PingFang SC"
                    p.font.size = Pt(size)
                    p.font.bold = bold
                    p.font.color.rgb = RGBColor.from_string(color)
                    p.space_after = Pt(10)
                return tb

            box(0.73, 0.45, 11.8, 0.4, "PILO    /    " + str(n).zfill(2), 15, "7366CE", True)
            box(0.7, 1.02, 11.8, 1.2, heading, 31 if len(heading) < 24 else 24, "252741", True)
            box(0.75, 2.45, 11.7, 4.48, "\n".join(body), 19 if sum(map(len, body)) < 150 else 17, "3E425B")
        ppt.save(buf)
    elif doc.format == "pdf":
        from reportlab.lib.colors import HexColor
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

        font_path = Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf")
        font = "PiloUnicode" if font_path.exists() else "STSong-Light"
        if font not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(
                TTFont(font, str(font_path)) if font_path.exists() else UnicodeCIDFont(font)
            )
        pdf = SimpleDocTemplate(
            buf,
            pagesize=A4,
            title=title,
            author="Pilo",
            topMargin=56,
            bottomMargin=55,
            leftMargin=54,
            rightMargin=54,
        )

        def style(size, leading, color):
            return ParagraphStyle(
                "Pilo",
                fontName=font,
                fontSize=size,
                leading=leading,
                wordWrap="CJK",
                textColor=HexColor(color),
                spaceAfter=8,
            )

        body_style = style(11.5, 19, "#2F334C")
        headings = style(15, 24, "#514498")
        content = [Paragraph(escape(title), style(21, 31, "#2A2940")), Spacer(1, 12)]
        for line in lines:
            if line.strip():
                content.append(
                    Paragraph(
                        escape(plain(line.lstrip("# "))), headings if line.startswith("#") else body_style
                    )
                )
        pdf.build(content)
    elif doc.format == "eml":
        msg = EmailMessage(policy=policy.SMTP)
        msg["Subject"] = title
        if doc.to:
            msg["To"] = doc.to
        msg["X-Unsent"] = "1"
        msg.set_content(text)
        return msg.as_bytes()
    elif doc.format == "ics":
        from icalendar import Calendar, Event

        check(doc.start and doc.start.tzinfo, "请选择带时区的开始时间", 422)
        c = Calendar()
        c.add("prodid", "-//Pilo//Calendar//ZH")
        c.add("version", "2.0")
        e = Event()
        e.add("uid", uid() + "@pilo.local")
        e.add("dtstamp", datetime.fromisoformat(stamp()))
        e.add("summary", title)
        e.add("description", text)
        e.add("dtstart", doc.start)
        e.add("dtend", doc.start + timedelta(minutes=doc.minutes))
        c.add_component(e)
        return c.to_ical()
    return buf.getvalue()


def asr_available():
    return all((ASR_DIR / p).exists() for p in (".venv/bin/python", "server.py", "model")) and os.access(
        FFMPEG, os.X_OK
    )


def transcribe(data, language="auto"):
    check(asr_available(), "本机 Whisper 转写组件还没有配置", 503)
    check(
        data.startswith((b"\x1aE\xdf\xa3", b"RIFF", b"OggS", b"FORM", b"ID3", b"\xff\xfb"))
        or data[4:8] == b"ftyp",
        "暂不支持这段音频的格式",
        415,
    )
    with tempfile.TemporaryDirectory(prefix="pilo-voice-") as tmp:
        root = Path(tmp)
        # Decode from an isolated pipe with network protocols disabled and cap duration.
        audio = root / "clip.wav"
        decoded = subprocess.run(
            [
                str(FFMPEG),
                "-nostdin",
                "-v",
                "error",
                "-protocol_whitelist",
                "pipe",
                "-i",
                "pipe:0",
                "-t",
                "120",
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-y",
                str(audio),
            ],
            input=data,
            capture_output=True,
            check=False,
            timeout=30,
        )
        check(not decoded.returncode and audio.exists(), "这段录音无法读取，请重新录制", 422)
        (root / "request.json").write_text(
            encode(
                {
                    "audio_path": str(audio),
                    "language": None if language == "auto" else language,
                    "initial_prompt": "",
                    "start_seconds": 0,
                    "duration_seconds": 120,
                }
            )
        )
        (root / "status.json").write_text("{}")
        try:
            res = subprocess.run(
                [str(ASR_DIR / ".venv/bin/python"), str(ASR_DIR / "server.py"), "--worker", tmp],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(504, "转写超时，请缩短录音后重试") from None
        check(
            not res.returncode and (root / "transcript.txt").exists(), "本机转写服务正忙，请稍后再试", 503
        )
        return (root / "transcript.txt").read_text().strip()


def routes(store):
    api = APIRouter(prefix="/api")

    @api.get("/voice")
    def voice():
        return {
            "neural": speech.available(),
            "actor": actor.runtime_ready(),
            "samples": bool(actor.prepared("How was your day?")),
            "system": speech.system_available(),
            "asr": asr_available(),
            "scenes": [
                {"topic": t, "line": q, "meaning": gloss, "example": a} for t, q, gloss, a in SCENES
            ],
        }

    @api.post("/voice/warm")
    def prepare_voice():
        return {"ready": actor.warm()}

    @api.post("/speak")
    def speak(body: speech.Speak):
        frames = speech.streaming(body)
        if frames is not None:
            try:
                first = next(frames)
            except (OSError, ValueError, StopIteration, subprocess.SubprocessError):
                frames.close()
                data, engine = speech.render(body.model_copy(update={"voice": "star"}))
                return Response(data, media_type="audio/wav", headers={"X-Pilo-Voice": engine})

            def packets():
                try:
                    yield first
                    yield from frames
                finally:
                    frames.close()

            return StreamingResponse(
                packets(),
                media_type="application/octet-stream",
                headers={
                    "X-Pilo-Voice": body.voice,
                    "X-Pilo-Format": "s16le-24000",
                    "X-Pilo-Tempo": str(speech.cartoon_rate(body)),
                },
            )
        data, engine = speech.render(body)
        return Response(data, media_type="audio/wav", headers={"X-Pilo-Voice": engine})

    @api.post("/extract")
    def load(file: UploadFile):
        data = file.file.read(UPLOAD_LIMIT + 1)
        check(len(data) <= UPLOAD_LIMIT, "单个文件不能超过 15 MB", 413)
        try:
            return extract(file.filename or "文件", data)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(422, "无法读取文件，请检查格式、密码和文件是否完整。") from None

    @api.post("/transcribe")
    def listen(file: UploadFile, language: Literal["auto", "zh", "en"] = Form("auto")):
        data = file.file.read(UPLOAD_LIMIT + 1)
        check(len(data) <= UPLOAD_LIMIT, "请把录音控制在两分钟以内", 413)
        return {"text": transcribe(data, language)}

    @api.post("/documents")
    def export(body: Document):
        try:
            return Response(
                render(body),
                media_type=MIME[body.format],
                headers={"Content-Disposition": f'attachment; filename="Pilo.{body.format}"'},
            )
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(422, "生成文件时发生错误，请检查内容和格式。") from None

    return api
