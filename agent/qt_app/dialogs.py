"""Settings, first-run setup, reviews and diagnostics as native dialogs."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar, QPushButton,
                               QSpinBox, QSplitter, QTabWidget, QVBoxLayout, QWidget, QWizard, QWizardPage)

from agent.qt_app.client import Client, CoreError, Stream
from agent.qt_app.widgets import Diff, label
from agent.qt_app.work import ask, call, later, problem

SOURCES = {"ollama": "Ollama (this PC)", "ollama-openai": "Ollama, OpenAI API", "lmstudio": "LM Studio", "llamacpp": "llama.cpp server",
           "vllm": "vLLM", "jan": "Jan", "localai": "LocalAI", "koboldcpp": "KoboldCpp", "tabbyapi": "TabbyAPI", "openai": "OpenAI",
           "gemini": "Google Gemini", "mistral": "Mistral", "groq": "Groq", "openrouter": "OpenRouter", "deepseek": "DeepSeek",
           "anthropic": "Anthropic Claude"}
MODE_HELP = {"ask": "Reading is free; every edit waits for your approval.",
             "auto": "Edits in the task's own copy happen without asking. Your folder still changes only when you merge.",
             "readonly": "OMNI can read files; it never changes any."}
OFF = "Commands, tests and git are off for tasks in this version."


def size(n: int | None) -> str:
    return "" if not n else f"{n / 1024 ** 3:.1f} GB" if n >= 1024 ** 3 else f"{n / 1024 ** 2:.0f} MB"


def pick_folder(owner: QWidget, start: str) -> str:
    return str(Path(chosen)) if (chosen := QFileDialog.getExistingDirectory(owner, "Choose a project folder", start)) else ""


def choose(box: QComboBox, value: Any) -> None:
    box.setCurrentIndex(max(0, box.findData(value)))


def combo(name: str, *items: tuple[str, Any]) -> QComboBox:
    box = QComboBox()
    box.setAccessibleName(name)
    if sys.platform != "win32":   # Qt announces the chosen entry instead of the name there: say what the list is for
        box.setAccessibleDescription(name)
    for text, data in items:
        box.addItem(text, data)
    return box


def spin(name: str, low: float, high: float, step: float, value: float) -> QSpinBox | QDoubleSpinBox:
    box = QDoubleSpinBox() if isinstance(step, float) else QSpinBox()
    box.setAccessibleName(name)
    box.setRange(low, high)
    box.setSingleStep(step)
    box.setValue(value)
    return box


class FolderField(QWidget):
    def __init__(self, value: str) -> None:
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(value)
        self.edit.setAccessibleName("Project folder")
        browse = QPushButton("&Browse…")
        browse.setAutoDefault(False)
        browse.clicked.connect(lambda: (f := pick_folder(self, self.edit.text())) and self.edit.setText(f))
        row.addWidget(self.edit)
        row.addWidget(browse)


class SettingsDialog(QDialog):
    def __init__(self, parent: QWidget, client: Client, settings: dict[str, Any], saved) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(620, 560)
        self.client, self.settings, self._saved = client, dict(settings), saved
        self.providers: dict[str, dict[str, Any]] = {}
        self.ollama: dict[str, Any] = {}
        self._pull: Stream | None = None
        self._asked = 0   # answers for a model source the user has already left are dropped
        s = self.settings

        tabs = QTabWidget()
        self.source = combo("Model source", (SOURCES.get(s["provider"], s["provider"]), s["provider"]))
        self.address = QLineEdit(s["base_url"])
        self.address.setAccessibleName("Server address")
        self.remote = QCheckBox()
        self.remote.setChecked(s["allow_remote"])
        self.source_note = label()
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setAccessibleName("Model")
        self.model.lineEdit().setAccessibleName("Model")   # the part that has the keyboard
        self.model.setCurrentText(s["model"])
        self.plan_note = label()
        self.use_plan = QPushButton()
        self.use_plan.setAutoDefault(False)
        self.use_plan.hide()
        self.pull_name = QLineEdit()
        self.pull_name.setPlaceholderText("for example qwen3:4b")
        self.pull_name.setAccessibleName("Name of a model to download")
        self.pull_button = QPushButton("&Download")
        self.pull_button.setAutoDefault(False)
        self.progress = QProgressBar()
        self.progress.setAccessibleName("Download progress")
        self.progress.hide()
        self.pull_row = QWidget()
        row = QHBoxLayout(self.pull_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.pull_name)
        row.addWidget(self.pull_button)

        page = QWidget()
        form = self.model_form = QFormLayout(page)
        form.addRow("Model &source", self.source)
        form.addRow("Server &address", self.address)
        form.addRow(self.remote)
        form.addRow(self.source_note)
        form.addRow("&Model", self.model)
        form.addRow("Download a model", self.pull_row)
        form.addRow(self.progress)
        self.num_ctx = spin("Context in tokens", 512, 1048576, 512, s["num_ctx"])
        form.addRow("&Context (tokens)", self.num_ctx)
        form.addRow(self.plan_note)
        form.addRow(self.use_plan)
        tabs.addTab(page, "Model")

        page = QWidget()
        form = QFormLayout(page)
        self.folder = FolderField(s["workspace"])
        form.addRow("&Project folder", self.folder)
        form.addRow(label("OMNI reads only this folder. A task works in its own copy; your folder changes when you merge."))
        self.mode = combo("Approvals", ("Ask first", "ask"), ("Automatic", "auto"), ("Read-only", "readonly"))
        choose(self.mode, s["mode"])
        self.mode_note = label()
        form.addRow("App&rovals", self.mode)
        form.addRow(self.mode_note)
        self.language = QLineEdit(s["output_language"])
        self.language.setMaxLength(80)
        self.language.setPlaceholderText("follow the project")
        form.addRow("Preferred &language for new code", self.language)
        tabs.addTab(page, "Project and approvals")

        page = QWidget()
        form = QFormLayout(page)
        self.temperature = spin("Temperature", 0, 2, 0.1, s["temperature"])
        self.minutes = spin("Time limit per task in minutes, 0 for none", 0, 480, 1, s["max_minutes"])
        self.steps = spin("Most steps per task", 1, 200, 1, s["max_steps"])
        self.tokens = spin("Most tokens per step", 64, 32768, 64, s["num_predict"])
        self.tool_mode = combo("Tool calling", ("Automatic", "auto"), ("Native", "native"), ("JSON fallback", "json"))
        choose(self.tool_mode, s["tool_mode"])
        self.think = combo("Thinking", ("Model default (recommended)", "default"), ("On", "on"), ("Low", "low"), ("Medium", "medium"),
                           ("High", "high"), ("Off (some models ramble instead)", "off"))
        choose(self.think, s["think"])
        for text, box in (("&Temperature", self.temperature), ("Time &limit per task (minutes, 0 = none)", self.minutes),
                          ("Most &steps per task", self.steps), ("Most to&kens per step", self.tokens),
                          ("Tool c&alling", self.tool_mode), ("T&hinking", self.think)):
            form.addRow(text, box)
        tabs.addTab(page, "Limits and model behaviour")

        self.error = label(kind="bad")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        box = QVBoxLayout(self)
        box.addWidget(tabs)
        box.addWidget(self.error)
        box.addWidget(self.buttons)

        self._timer = QTimer(self, singleShot=True, interval=300)
        self._timer.timeout.connect(self._ask_plan)
        self.source.currentIndexChanged.connect(self._source_changed)
        self.remote.toggled.connect(self._show_source)
        self.address.editingFinished.connect(self._load_models)
        self.model.currentTextChanged.connect(lambda _: self._timer.start())
        self.num_ctx.valueChanged.connect(lambda _: self._timer.start())
        self.mode.currentIndexChanged.connect(self._show_mode)
        self.pull_button.clicked.connect(self.pull)
        self.pull_name.returnPressed.connect(self.pull)
        self.use_plan.clicked.connect(lambda: self.num_ctx.setValue(self.use_plan.property("tokens")))
        self._show_mode()
        self._show_source()
        call(self, lambda: client.get("providers")["providers"], self._have_providers, self._fail)
        call(self, lambda: client.get("health")["ollama"], self._have_ollama, self._fail)

    def _fail(self, exc: CoreError) -> None:
        self.error.setText(str(exc))

    def _show_mode(self) -> None:
        self.mode_note.setText(f"{MODE_HELP[self.mode.currentData()]} {OFF}")

    def _have_providers(self, found: list[dict[str, Any]]) -> None:
        self.providers = {p["name"]: p for p in found}
        current = self.source.currentData()
        self.source.blockSignals(True)
        self.source.clear()
        for p in sorted(found, key=lambda p: p["remote"]):
            self.source.addItem(SOURCES.get(p["name"], p["name"]) + (" (online, your own API key)" if p["remote"] else ""), p["name"])
        choose(self.source, current)
        self.source.blockSignals(False)
        self._show_source()
        self._load_models()

    def _have_ollama(self, status: dict[str, Any]) -> None:
        self.ollama = status
        self._show_source()

    def _source_changed(self) -> None:
        name = self.source.currentData()
        self.address.clear()
        self.model.clear()
        self.model.setCurrentText(self.settings["model"] if name == self.settings["provider"] else "")
        self._show_source()
        self._load_models()

    def _show_source(self) -> None:
        name = self.source.currentData()
        p, is_ollama = self.providers.get(name, {}), name == "ollama"
        online = bool(p.get("remote"))
        self.model_form.setRowVisible(self.address, not is_ollama and not online)
        self.address.setPlaceholderText(f"default {p.get('base_url', '')}")
        self.model_form.setRowVisible(self.pull_row, is_ollama)
        self.pull_button.setEnabled(bool(self.ollama.get("ok")) and self._pull is None)
        # the core decides what counts as another computer; here any typed address offers the choice
        address = (self.ollama.get("base_url", "") if self.ollama.get("remote") else "") if is_ollama else "" if online else self.address.text()
        self.model_form.setRowVisible(self.remote, online or bool(address))
        self.remote.setText(f"Allow remote models: your task and project files are sent to {address or SOURCES.get(name, name)}"
                            + (" (needed only if that is another computer)" if address else ""))
        if is_ollama:
            note = (f"Connected: Ollama {self.ollama.get('version')} at {self.ollama.get('base_url')}" if self.ollama.get("ok")
                    else self.ollama.get("error", "Checking Ollama…") + ("\nStart Ollama, then open Settings again." if self.ollama else ""))
        elif p.get("key_env"):
            note = (f"API key found in {p['key_env']}." if p["key_set"] else
                    f"Set the {p['key_env']} environment variable to your API key, then restart OMNI. "
                    "Subscription logins (ChatGPT Plus, Claude Pro) cannot be used here.")
        else:
            note = ""
        self.source_note.setText(note)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(not online or self.remote.isChecked())

    def _load_models(self) -> None:
        name, address = self.source.currentData(), self.address.text().strip()
        p = self.providers.get(name, {})
        self._asked += 1
        mine = self._asked
        if (p.get("remote") and not self.remote.isChecked()) or (p.get("key_env") and not p.get("key_set")):
            return

        def have(names: list[tuple[str, str]]) -> None:
            if mine != self._asked:
                return
            chosen = self.model.currentText()
            self.model.clear()
            for model, info in names:
                self.model.addItem(model)
                self.model.setItemData(self.model.count() - 1, info, Qt.ItemDataRole.ToolTipRole)
            self.model.setCurrentText(chosen)
        if name == "ollama":
            call(self, lambda: [(m["name"], " · ".join(x for x in (m["parameter_size"], m["quantization"], size(m["size_bytes"])) if x))
                                for m in self.client.get("models")["models"]], have, lambda exc: None)   # the note above says why
        else:
            call(self, lambda: [(m, "") for m in self.client.get(f"providers/{name}/models", base_url=address)["models"]], have, self._fail)

    def _ask_plan(self) -> None:
        self.use_plan.hide()
        self.plan_note.clear()
        model, tokens = self.model.currentText().strip(), self.num_ctx.value()
        if self.source.currentData() != "ollama" or not model:
            return

        def have(plan: dict[str, Any]) -> None:
            if (model, tokens) != (self.model.currentText().strip(), self.num_ctx.value()):
                return
            card, best = plan["gpu"], plan["recommended_ctx"]
            text = f"{card['name']}, {size(card['total_bytes'])}. " if card else "No NVIDIA GPU detected. "
            if plan["current_fits"] is False:
                text += f"This context needs about {size(plan.get('current_estimate_bytes'))} and will spill to the CPU (2-3 times slower). "
            elif plan["current_fits"]:
                text += "This context fits on the GPU. "
            text += f"Recommended: {best}."
            text += f"\n{plan['reason']}" if plan["fits"] is False or not card else ""
            self.plan_note.setText(text + (f"\n{plan['ram_advice']}" if plan.get("ram_advice") else ""))
            self.use_plan.setText(f"&Use {best}")
            self.use_plan.setProperty("tokens", best)
            self.use_plan.setVisible(best != tokens)
        call(self, lambda: self.client.get("runtime/plan", model=model, num_ctx=tokens), have, lambda exc: None)

    def pull(self) -> None:
        name = self.pull_name.text().strip()
        if not name or self._pull is not None or not self.ollama.get("ok"):
            return
        self.error.clear()
        self._pull = Stream()
        self.pull_button.setEnabled(False)
        self.progress.setValue(0)
        self.progress.show()

        def show(status: str, percent: int) -> None:
            self.progress.setFormat(f"{status} %p%")
            self.progress.setValue(percent)

        def ended(exc: CoreError | None = None) -> None:
            self._pull = None
            self.progress.hide()
            self._show_source()
            if exc:
                self._fail(exc)
            else:
                self.pull_name.clear()
                self.model.setCurrentText(name if ":" in name else f"{name}:latest")
                self._load_models()
        stream = self._pull
        call(self, lambda: self.client.pull(name, lambda s, p: later(self, lambda: show(s, p)), stream), lambda _: ended(), ended)

    def values(self) -> dict[str, Any]:
        return {**self.settings, "provider": self.source.currentData(), "base_url": self.address.text().strip(),
                "allow_remote": self.remote.isChecked(), "model": self.model.currentText().strip(),
                "workspace": self.folder.edit.text().strip(), "mode": self.mode.currentData(), "num_ctx": self.num_ctx.value(),
                "output_language": self.language.text().strip(), "temperature": round(self.temperature.value(), 2),
                "max_minutes": self.minutes.value(), "max_steps": self.steps.value(), "num_predict": self.tokens.value(),
                "tool_mode": self.tool_mode.currentData(), "think": self.think.currentData()}

    def save(self) -> None:
        self.error.clear()
        body = self.values()
        self.buttons.setEnabled(False)

        def failed(exc: CoreError) -> None:
            self.buttons.setEnabled(True)
            self._fail(exc)
        call(self, lambda: self.client.call("PUT", "settings", body), lambda s: (self._saved(s), self.accept()), failed)

    def done(self, result: int) -> None:
        if self._pull:   # Ollama keeps what it has; downloading the same name again continues
            self._pull.close()
        super().done(result)


class SetupWizard(QWizard):
    """First run (OMNI-DESK-010). Nothing is downloaded or sent anywhere from here, and it can be skipped."""

    def __init__(self, parent: QWidget, client: Client, info: dict[str, Any], saved) -> None:
        super().__init__(parent)
        self.setWindowTitle("Set up OMNI")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setOption(QWizard.WizardOption.HaveCustomButton1)
        self.setButtonText(QWizard.WizardButton.CustomButton1, "&Skip setup")
        self.client, self.info, self._saved = client, info, saved
        s, hw = info["settings"], info["hardware"]
        ram, card, disk = hw["ram"], hw["gpu"], hw["disk"]
        ok = info["ollama"]["ok"]
        self._page("Welcome", "OMNI is a coding assistant that runs on this PC. Your code stays here unless you turn on a remote model yourself.",
                   "The next steps check your PC, pick a model and choose the project folder. You can change all of it later in Settings.")
        self._page("Your PC", f"System: {hw['os']}",
                   f"Memory: {size(ram['total_bytes'])} ({size(ram['available_bytes'])} free now)" if ram else "Memory: unknown",
                   f"GPU: {card['name']}, {size(card['total_bytes'])}" if card else "GPU: no NVIDIA GPU found",
                   f"Free disk: {size(disk['free_bytes'])}" if disk else "Free disk: unknown",
                   "Ollama is running." if ok else "Ollama is not running. Start it to use models on this PC.", info["recommendation"])
        page = self._page("Model", info["recommendation"])
        self.model = combo("Model", ("Choose later", ""))
        page.layout().addWidget(self.model)
        self.model_note = label("" if ok else "Ollama is not running, so no local models were found. You can download a model or use "
                                "another source (LM Studio, llama.cpp and others) in Settings.")
        page.layout().addWidget(self.model_note)
        self._page("Privacy", "Stays on this PC: your code, chats, task history and the audit log.",
                   "Remote models are off. If you turn them on in Settings, the files a task reads are sent to that provider. Keys are read "
                   "only from environment variables.", "A task works in its own copy of your project. Your folder changes only when you review "
                   "the changes and merge them.", OFF)
        page = self._page("Project folder", "OMNI reads only the folder you choose here.")
        self.folder = FolderField(s["workspace"])
        page.layout().addWidget(self.folder)
        self.error = label(kind="bad")
        page.layout().addWidget(self.error)
        self.customButtonClicked.connect(lambda _: self._save({**s, "setup_done": True}))
        if ok:
            call(self, lambda: client.get("models")["models"], self._have_models, lambda exc: self.model_note.setText(str(exc)))

    def _page(self, title: str, *text: str) -> QWizardPage:
        page = QWizardPage()
        page.setTitle(title)
        box = QVBoxLayout(page)
        for t in text:
            box.addWidget(label(t))
        self.addPage(page)
        return page

    def _have_models(self, models: list[dict[str, Any]]) -> None:
        for m in models:
            self.model.addItem(f"{m['name']} ({size(m['size_bytes'])})", m["name"])
        choose(self.model, self.info["settings"]["model"])
        if not models:
            self.model_note.setText("Ollama has no models yet. You can download one in Settings.")

    def accept(self) -> None:
        s = self.info["settings"]
        self._save({**s, "model": self.model.currentData() or s["model"], "workspace": self.folder.edit.text().strip(), "setup_done": True})

    def _save(self, body: dict[str, Any]) -> None:
        self.error.clear()

        def failed(exc: CoreError) -> None:   # shown on the last page, where the folder is
            self.error.setText(str(exc))
            if self.currentPage() is not self.page(self.pageIds()[-1]):
                problem(self, str(exc))
        call(self, lambda: self.client.call("PUT", "settings", body), lambda s: (self._saved(s), QDialog.accept(self)), failed)


class ReviewDialog(QDialog):
    """An isolated task's changes. Nothing is in the user's folder yet; Merge writes the ticked files, exactly as shown."""

    def __init__(self, parent: QWidget, client: Client, sid: str, finished) -> None:
        super().__init__(parent)
        self.setWindowTitle("Review changes")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(980, 640)
        self.client, self.sid, self._finished, self.review = client, sid, finished, None
        self.where = label("Loading…")
        self.flagged = label(kind="warn")
        self.flagged.hide()
        self.files = QListWidget()
        self.files.setAccessibleName("Changed files. Tick the ones to merge")
        self.diff = Diff(name="Changes in the selected file")
        self.error = label(kind="bad")
        split = QSplitter()
        split.addWidget(self.files)
        split.addWidget(self.diff)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 700])
        self.buttons = QDialogButtonBox()
        self.merge_button = self.buttons.addButton("&Merge into my folder", QDialogButtonBox.ButtonRole.ActionRole)
        self.discard_button = self.buttons.addButton("&Discard…", QDialogButtonBox.ButtonRole.DestructiveRole)
        close = self.buttons.addButton(QDialogButtonBox.StandardButton.Close)
        for b in (self.merge_button, self.discard_button):   # Enter must neither merge nor delete
            b.setAutoDefault(False)
        close.setDefault(True)
        self.buttons.rejected.connect(self.reject)
        self.merge_button.clicked.connect(self.merge)
        self.discard_button.clicked.connect(self.discard)
        box = QVBoxLayout(self)
        for w in (self.where, self.flagged, split, self.error, self.buttons):
            box.addWidget(w, 1 if w is split else 0)
        self.files.currentRowChanged.connect(lambda i: self.review and self.diff.setPlainText(self.review["changes"][i]["diff"] if i >= 0 else ""))
        self.files.itemChanged.connect(lambda _: self._count())
        self.merge_button.setEnabled(False)
        call(self, lambda: client.get(f"sessions/{sid}/worktree"), self._have, lambda exc: (self.where.clear(), self.error.setText(str(exc))))

    def _have(self, review: dict[str, Any]) -> None:
        self.review = review
        self.where.setText(f"Your folder: {review['repo']}\nIt has not been changed. Ticked files are written into it when you merge."
                           if review["files"] else f"Your folder: {review['repo']}\nThe task changed nothing that can be merged.")
        if review["flagged"]:
            self.flagged.setText(f"Look closely: git, GitHub or your editor act on {', '.join(review['flagged'])}.")
            self.flagged.show()
        for change in review["changes"]:
            item = QListWidgetItem(change["path"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.files.addItem(item)
        self.files.setCurrentRow(0)
        self._count()

    def ticked(self) -> list[int]:
        return [i for i in range(self.files.count()) if self.files.item(i).checkState() == Qt.CheckState.Checked]

    def _count(self) -> None:
        n, total = len(self.ticked()), self.files.count()
        self.merge_button.setText("&Merge into my folder" if n == total else f"&Merge {n} of {total} files into my folder")
        self.merge_button.setEnabled(n > 0)

    def _act(self, run, message) -> None:
        self.buttons.setEnabled(False)
        self.files.setEnabled(False)
        self.error.clear()

        def failed(exc: CoreError) -> None:
            self.buttons.setEnabled(True)
            self.files.setEnabled(True)
            self.error.setText(str(exc))
        call(self, run, lambda r: (self._finished(message(r)), self.accept()), failed)

    def merge(self) -> None:
        body = {"review": self.review["review"], "files": self.ticked()}
        rest = self.files.count() - len(body["files"])
        self._act(lambda: self.client.post(f"sessions/{self.sid}/worktree/merge", body),
                  lambda r: f"Merged {len(r['merged'])} file(s) into your folder"
                  + (f". {rest} not merged: still in the task's own copy" if rest else ""))

    def discard(self) -> None:
        if ask(self, "Delete this task's own copy? Changes you have not merged are lost."):
            self._act(lambda: self.client.post(f"sessions/{self.sid}/worktree/discard"), lambda _: "The task's own copy was deleted")


class ChangesDialog(QDialog):
    """What a finished task changed, against how each file was before it. Read-only."""

    def __init__(self, parent: QWidget, client: Client, sid: str) -> None:
        super().__init__(parent)
        self.setWindowTitle("Changes made by the task")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(900, 600)
        view = Diff("Loading…")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        box = QVBoxLayout(self)
        box.addWidget(view)
        box.addWidget(buttons)
        call(self, lambda: client.get(f"sessions/{sid}/changes")["files"],
             lambda files: view.setPlainText("\n\n".join(f"{f['path']}\n{f['diff']}" for f in files) or "This task changed no files."),
             lambda exc: view.setPlainText(str(exc)))


class PromoteDialog(QDialog):
    """A chat becomes a task only here, after the user has read and edited the request (OMNI-CHAT-004)."""

    def __init__(self, parent: QWidget, client: Client, draft: dict[str, Any], started) -> None:
        super().__init__(parent)
        self.setWindowTitle("Review task")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(640, 520)
        self.task = QPlainTextEdit(draft["task"])
        self.task.setAccessibleName("Task")
        self.task.setTabChangesFocus(True)
        self.error = label(kind="bad")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        start = self.buttons.addButton("&Start task", QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.rejected.connect(self.reject)
        self.buttons.accepted.connect(self.start)
        start.setEnabled(bool(draft["workspace"]))
        self.client, self.draft, self._started = client, draft, started
        box = QVBoxLayout(self)
        box.addWidget(label("Edit this so it says exactly what you want done. The chat notes are for reference."))
        box.addWidget(self.task, 1)
        model = f"{draft['provider']} · " if draft["provider"] != "ollama" else ""
        box.addWidget(label(f"Project folder: {draft['workspace'] or 'not set. Choose one in Settings'}\n"
                            f"Approvals: {MODE_HELP.get(draft['mode'], draft['mode'])}\nModel: {model}{draft['model'] or 'not set'}\n{OFF}"))
        box.addWidget(self.error)
        box.addWidget(self.buttons)

    def start(self) -> None:
        text = self.task.toPlainText().strip()
        if not text:
            return
        self.buttons.setEnabled(False)

        def failed(exc: CoreError) -> None:
            self.buttons.setEnabled(True)
            self.error.setText(str(exc))
        call(self, lambda: self.client.post("sessions", {"task": text, "conversation_id": self.draft["conversation_id"]}, timeout=600),
             lambda s: (self._started(s), self.accept()), failed)


def report_text(diag: dict[str, Any], version: str, logs: dict[str, str]) -> str:
    """The exported report. Checks hold no keys or file contents; the user's home folder is written as ~."""
    system = diag["system"]
    out = [f"OMNI {version} diagnostics, {datetime.now():%Y-%m-%d %H:%M}",
           f"{system['os']}, Python {system['python']}, {'packaged app' if system['packaged'] else 'from source'}", "",
           *(f"{c['status'].upper():6}{c['name']}: {c['detail']}" for c in diag["checks"])]
    for name, text in logs.items():
        out += ["", f"--- end of {name} ---", text.strip() or "(empty)"]
    text = "\n".join(out)
    for home in {str(Path.home()), Path.home().as_posix(), str(Path.home()).replace("\\", "\\\\")}:
        text = text.replace(home, "~")
    return text + "\n"


def log_tails(lines: int = 100) -> dict[str, str]:
    from agent.settings import config_dir
    out = {}
    for name in ("core.log", "omni.log"):
        try:
            with open(config_dir() / name, "rb") as f:
                f.seek(max(0, f.seek(0, 2) - 200_000))
                out[name] = "\n".join(f.read().decode("utf-8", "replace").splitlines()[-lines:])
        except OSError:
            pass
    return out


class DiagnosticsDialog(QDialog):
    def __init__(self, parent: QWidget, client: Client, version: str) -> None:
        super().__init__(parent)
        self.setWindowTitle("Diagnostics")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(680, 480)
        self.client, self.version, self.diag = client, version, None
        self.checks = QListWidget()
        self.checks.setAccessibleName("Health checks")
        self.checks.setWordWrap(True)
        self.note = label()
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.buttons.rejected.connect(self.reject)

        def button(text: str, act) -> QPushButton:
            b = self.buttons.addButton(text, QDialogButtonBox.ButtonRole.ActionRole)
            b.setAutoDefault(False)
            b.clicked.connect(act)
            return b
        button("Check &again", self.load)
        self.export_button = button("&Export report…", self.export)
        self.restore_button = button("&Restore history from backup…", self.restore)
        self.restore_button.hide()
        box = QVBoxLayout(self)
        box.addWidget(self.checks)
        box.addWidget(self.note)
        box.addWidget(self.buttons)
        self.load()

    def load(self) -> None:
        self.export_button.setEnabled(False)
        self.note.setText("Checking…")
        call(self, lambda: self.client.get("diagnostics"), self._have, lambda exc: self.note.setText(str(exc)))

    def _have(self, diag: dict[str, Any]) -> None:
        self.diag = diag
        self.checks.clear()
        for c in diag["checks"]:
            self.checks.addItem(f"{ {'ok': '✓ OK', 'warn': '! Note'}.get(c['status'], '✕ Problem') }   {c['name']}: {c['detail']}")
        self.restore_button.setVisible(any(c.get("can_restore") for c in diag["checks"]))
        self.export_button.setEnabled(True)
        self.note.setText("The report holds these checks and the end of OMNI's own logs. It contains no keys and no contents of your files.")

    def export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export report", str(Path.home() / f"omni-diagnostics-{datetime.now():%Y%m%d-%H%M}.txt"),
                                              "Text files (*.txt)")
        if path:
            self.write(Path(path))

    def write(self, path: Path) -> None:
        try:
            path.write_text(report_text(self.diag, self.version, log_tails()), encoding="utf-8")
        except OSError as exc:
            self.note.setText(f"Not saved: {exc}")
        else:
            self.note.setText(f"Saved: {path}")

    def restore(self) -> None:
        if ask(self, "Restore the copy of your history saved before the failed upgrade? The current file is kept."):
            call(self, lambda: self.client.post("recovery/restore-backup"),
                 lambda r: (self.load(), problem(self, r["previous_file_kept_as"])), lambda exc: self.note.setText(str(exc)))


