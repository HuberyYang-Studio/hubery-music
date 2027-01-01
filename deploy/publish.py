"""音乐站受限发布入口。仅依赖 Python 标准库和 curl。"""

import fcntl
import hashlib
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path

SITE = Path("/www/wwwroot/hubery-music")
WORK = Path("/www/.hubery-music-deploy")
DOMAIN = "music.huberyyang.site"
COMMIT = re.compile(r"[0-9a-f]{40}")
ASSET = re.compile(
    r"assets/(?:[a-zA-Z0-9_.-]+-[a-zA-Z0-9_-]{8,}\.(?:js|css|svg)"
    r"|pwa-manifest-[0-9a-f]{12}\.json"
    r"|pwa-(?:apple-touch-icon|(?:icon|maskable)-(?:192|512)|startup-\d{3,4}x\d{3,4})-[0-9a-f]{12}\.png)"
)
MAX_PACKAGE = 8 * 1024 * 1024
MAX_CONTENT = 32 * 1024 * 1024


INITIAL = "dd595deda95ab9cd3a8cff60fb151648dd0f2d10"
INITIAL_TREE = "f3f91ff196fc5d53e11f6de5e2361ebb87aa6b2cfcf757a5decbc1044e48312c"
REQUEST = re.compile(r"studio-v1 music (apply|verify) ([1-9][0-9]{0,19}) ([a-f0-9]{40}) ([a-f0-9]{40}) ([a-f0-9]{40})")
RECORD = re.compile(r"([1-9][0-9]{0,19}) (apply|verify|unchanged|failed) ([a-f0-9]{40}) ([a-f0-9]{40}) ([a-f0-9]{64})")
MARKER = b'  <meta name="studio-deploy" content="v1">\n'


def fingerprint(files):
    digest = hashlib.sha256()
    for name, content in sorted(files.items()):
        digest.update(name.encode() + b"\0" + hashlib.sha256(content).digest())
    return digest.hexdigest()


def verify_initial(original, files):
    entry = original["index.html"]
    anchor = b'  <meta charset="utf-8">\n'
    if entry.count(anchor) != 1 or MARKER in entry or files != {
        **original, "index.html": entry.replace(anchor, anchor + MARKER, 1)
    }:
        raise ValueError("首次接入只允许增加部署版本标识")


class Entry(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets = set()
        self.module = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and attrs.get("type") == "module":
            self.module = True
            self.assets.add(attrs.get("src"))
        if tag == "link" and attrs.get("rel") in (
            "stylesheet", "modulepreload", "icon", "manifest", "apple-touch-icon", "apple-touch-startup-image"
        ):
            self.assets.add(attrs.get("href"))


def validate(files):
    entry = Entry()
    entry.feed(files.get("index.html", b"").decode("utf-8"))
    entry.close()
    if not entry.module or not entry.assets <= {"/" + name for name in files if ASSET.fullmatch(name)}:
        raise ValueError("首页缺少模块入口或引用的构建资源不完整")
    for name, content in files.items():
        if not content or (name != "index.html" and not ASSET.fullmatch(name)):
            raise ValueError("发布包只能包含首页和非空的指纹资源")
    return files


def receive(stream):
    header = re.fullmatch(rb"([0-9a-f]{40}) ([0-9a-f]{64})\n", stream.readline(107))
    if not header:
        raise ValueError("提交号或摘要格式错误")
    data = stream.read(MAX_PACKAGE + 1)
    if len(data) > MAX_PACKAGE or hashlib.sha256(data).hexdigest() != header[2].decode():
        raise ValueError("发布包过大或传输不完整")

    files = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 512 or sum(item.file_size for item in entries) > MAX_CONTENT:
                raise ValueError("解压大小或文件数超限")
            for item in entries:
                name = item.filename
                if name == "assets/" and item.is_dir():
                    continue
                if name in files or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG):
                    raise ValueError("归档含重复路径或特殊文件")
                files[name] = archive.read(item)
    except zipfile.BadZipFile as exc:
        raise ValueError("无效的 ZIP 归档") from exc
    return header[1].decode(), validate(files)


def release_paths(path):
    # 故障版本可能缺文件。只有准备启用的版本才要求入口和资源完整。
    if path.is_symlink() or not path.is_dir():
        raise ValueError("版本目录异常")
    assets = path / "assets"
    if assets.is_symlink() or (assets.exists() and not assets.is_dir()):
        raise ValueError("静态资源目录异常")
    for item in path.iterdir():
        if item == assets:
            continue
        if item.name != "index.html" or item.is_symlink() or not item.is_file():
            raise ValueError("版本目录含非本站文件")
        yield item.name, item
    if assets.exists():
        for item in assets.iterdir():
            name = "assets/" + item.name
            if item.is_symlink() or not item.is_file() or not ASSET.fullmatch(name):
                raise ValueError("版本内含非本站资源")
            yield name, item


def read_release(path):
    return validate({name: item.read_bytes() for name, item in release_paths(path)})


def health(files):
    # 从本机走实际站点和证书，不能把相邻站点的 200 当作本次切换成功。
    for name, content in files.items():
        path = "" if name == "index.html" else name
        response = subprocess.run([
            "curl", "-q", "--fail", "--silent", "--show-error", "--max-time", "5",
            "--noproxy", "*", "--resolve", f"{DOMAIN}:443:127.0.0.1",
            f"https://{DOMAIN}/{path}",
        ], check=True, stdout=subprocess.PIPE)
        if response.stdout != content:
            raise RuntimeError("线上静态文件与本次构建不一致")


class Publisher:
    def __init__(self, site, work, check=health):
        self.site = site
        self.work = work
        self.releases = site / "releases"
        self.check = check

    def current(self):
        link = self.site / "current"
        if not os.path.lexists(link):
            return None
        if not link.is_symlink() or not re.fullmatch(r"releases/[a-f0-9]{40}", os.readlink(link)):
            raise ValueError("当前版本指针异常")
        return self.site / os.readlink(link)

    def fallback(self, path, name):
        link = path / name
        if not os.path.lexists(link):
            return None
        if not link.is_symlink() or not re.fullmatch(r"\.\./[a-f0-9]{40}/dist", os.readlink(link)):
            raise ValueError("资源回退指针异常")
        return self.releases / Path(os.readlink(link)).parent.name

    @contextmanager
    def locked(self, *, existing=False):
        for path in (self.site, self.work, self.releases):
            if not existing and path == self.releases:
                path.mkdir(exist_ok=True)
            if path.is_symlink() or not path.is_dir():
                raise ValueError("发布根目录异常")
        flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
        if not existing:
            flags |= os.O_CREAT
        lock_path = self.work / "deploy.lock"
        with os.fdopen(os.open(lock_path, flags, 0o600), "rb") as lock:
            meta = os.fstat(lock.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or not os.path.samestat(meta, lock_path.lstat()):
                raise ValueError("发布锁不符合预期")
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            current = self.current()
            previous = None
            if current:
                self.check_layout(current)
                previous = self.fallback(current, "previous")
                if previous:
                    if current == previous:
                        raise ValueError("两个版本不能相同")
                    self.check_layout(previous)
            yield current, previous

    def check_layout(self, path):
        if path.is_symlink() or not path.is_dir():
            raise ValueError("版本目录异常")
        if {p.name for p in path.iterdir()} - {"dist", "previous"}:
            raise ValueError("有未完成的切换或非发布文件，请核对后继续")
        self.fallback(path, "previous")
        dict(release_paths(path / "dist"))

    def switch(self, target, files, current, previous):
        link = self.site / "current"
        # 候选目录先组装完整，只切一个指针。恢复用链接在切换前创建。
        with tempfile.TemporaryDirectory(dir=self.site) as temp:
            new, restore = Path(temp) / "new", Path(temp) / "restore"
            new.symlink_to(target.relative_to(self.site))
            if current:
                restore.symlink_to(current.relative_to(self.site))
                (target / "previous").unlink(missing_ok=True)
                (target / "previous").symlink_to(f"../{current.name}/dist")
            grace = target / "grace"
            if previous and target != previous:
                grace.symlink_to(f"../{previous.name}/dist")
            new.replace(link)
            try:
                self.check(files)
            except BaseException:
                if current:
                    restore.replace(link)
                    (target / "previous").unlink(missing_ok=True)
                else:
                    link.unlink()
                raise
            grace.unlink(missing_ok=True)
            if current:
                (current / "previous").unlink(missing_ok=True)

    def _admit(self, current, previous):
        if not current or not previous:
            raise ValueError("缺少在役或回退版本")
        if os.path.lexists(previous / "previous"):
            raise ValueError("备用版持有意外指针")
        allowed = {"deploy.lock", "studio-run"}
        if {p.name for p in self.work.iterdir()} - allowed:
            raise ValueError("上一次发布有未处理的临时文件")
        if {p.name for p in self.site.iterdir()} != {"current", "releases"}:
            raise ValueError("站点存在未登记的目录")
        if set(self.releases.iterdir()) != {current, previous}:
            raise ValueError("等待处理上一轮发布")
        for version in (current, previous):
            for _, path in release_paths(version / "dist"):
                if path.stat().st_nlink != 1:
                    raise ValueError("资源包含硬链接")

    def _reserve(self, files):
        disk = os.statvfs(self.releases)
        block = disk.f_frsize
        needed = sum((len(data) + block - 1) // block for data in files.values())
        if disk.f_bavail * block < (needed + 16) * block + (64 << 20) or disk.f_favail < len(files) + 128:
            raise ValueError("空间或文件节点不足，保留原版本")

    def _claim(self, run, mode, target, base, parent, previous, original, files):
        # 一条原子覆盖的记录。用实际指针与文件摘要区分申请和切换成功。
        path = self.work / "studio-run"
        prior = None
        if os.path.lexists(path):
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 192:
                raise ValueError("运行记录异常")
            prior = RECORD.fullmatch(path.read_text("ascii"))
            if not prior or int(prior[1]) >= run:
                raise ValueError("过期、重复或无效的运行")
        tree = fingerprint(original)
        if prior:
            # 成功切换要同时对上回退指针。未切换的回执只认原版和未占用的目标。
            if prior[2] == "apply":
                valid = prior[3] == base and prior[4] == previous
            else:
                valid = prior[3] not in (base, previous) and prior[4] == base
            if not valid or prior[5] != tree:
                raise ValueError("回执与在役版本不匹配，请核对回退或中断情况")
        if base == INITIAL:
            if tree != INITIAL_TREE or (prior and prior[2] not in ("verify", "failed")):
                raise ValueError("首次接入基线有变")
            if mode == "apply" and (files == original or not prior or prior[2] != "verify" or prior[3] != parent):
                raise ValueError("首发前的同版核验回执不匹配")
        elif not prior or mode != "apply" or prior[2] == "verify":
            raise ValueError("缺少在役版本回执或请求模式不符")
        if mode == "apply" and files == original:
            mode = "unchanged"
        self._write_record(run, mode, target, base, files)

    def _write_record(self, run, mode, target, base, files):
        path = self.work / "studio-run"
        with tempfile.TemporaryDirectory(dir=self.work) as tmp:
            slot = Path(tmp) / "run"
            with slot.open("xb") as output:
                output.write(f"{run} {mode} {target} {base} {fingerprint(files)}".encode("ascii"))
                output.flush()
                os.fsync(output.fileno())
            slot.replace(path)
            directory = os.open(self.work, os.O_DIRECTORY | os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)

    def automatic(self, command, stream):
        if command == "studio-v1 music status":
            with self.locked(existing=True) as (current, previous):
                self._admit(current, previous)
                return "CURRENT " + current.name
        match = REQUEST.fullmatch(command)
        if not match:
            raise ValueError("无效的发布命令")
        mode, run, base, parent, target = match.groups()
        sha, files = receive(stream)
        if sha != target:
            raise ValueError("构建版本不符")
        with self.locked(existing=True) as (current, previous):
            self._admit(current, previous)
            if current.name != base or target in (current.name, previous.name):
                raise ValueError("基线变动或请求重放")
            original = read_release(current / "dist")
            read_release(previous / "dist")
            if mode == "verify" and files != original:
                raise ValueError("核验包与线上内容不一致")
            if mode == "apply" and base == INITIAL:
                verify_initial(original, files)
            self.check(original)
            if mode == "apply" and files != original:
                self._reserve(files)
            self._claim(int(run), mode, target, base, parent, previous.name, original, files)
            if mode == "verify":
                return "VERIFIED " + base
            if files == original:
                return "UNCHANGED " + base
            try:
                self._publish_locked(sha, files, current, previous)
            except BaseException:
                if self.current() == current:
                    # 只有原版恢复健康才允许新运行继续，恢复不明时保留原申请。
                    self.check(original)
                    self._write_record(int(run), "failed", target, base, original)
                raise
            return "DEPLOYED " + sha

    def publish(self, stream):
        sha, files = receive(stream)
        with self.locked() as (current, previous):
            self._publish_locked(sha, files, current, previous)

    def _publish_locked(self, sha, files, current, previous):
        target = self.releases / sha
        if target in (current, previous):
            if read_release(target / "dist") != files:
                raise ValueError("相同提交的构建内容不一致")
            if target == current:
                self.check(files)
                return
        elif os.path.lexists(target):
            raise ValueError("版本目录已存在且不属于当前两版")
        for version in (current, previous):
            if version:
                for key, path in release_paths(version / "dist"):
                    if key != "index.html" and key in files and files[key] != path.read_bytes():
                        raise ValueError("相同指纹资源的内容发生变化")
        if target != previous:
            with tempfile.TemporaryDirectory(dir=self.releases) as stage:
                root = Path(stage) / "release"
                (root / "dist/assets").mkdir(parents=True)
                for name, content in files.items():
                    (root / "dist" / name).write_bytes(content)
                root.rename(target)
        try:
            self.switch(target, files, current, previous)
        except BaseException:
            if target != previous and self.current() != target:
                shutil.rmtree(target)
            raise
        if previous and previous != target:
            shutil.rmtree(previous)

    def rollback(self, expected):
        with self.locked() as (current, previous):
            if not previous or current.name != expected:
                raise ValueError("无上一成功版或当前版本已变更")
            self.switch(previous, read_release(previous / "dist"), current, previous)


if __name__ == "__main__":
    os.umask(0o022)
    app = Publisher(SITE, WORK)
    if sys.argv[1:] == ["publish"]:
        command = os.environ.get("SSH_ORIGINAL_COMMAND", "")
        if command != "studio-v1 music status" and not REQUEST.fullmatch(command):
            sys.exit("legacy publish frozen")
        try:
            print(app.automatic(command, sys.stdin.buffer))
        except Exception:
            sys.exit("studio release held")
        sys.exit(0)
    elif len(sys.argv) == 3 and sys.argv[1] == "rollback" and COMMIT.fullmatch(sys.argv[2]):
        app.rollback(sys.argv[2])
    else:
        sys.exit("用法：publish 或 rollback <当前完整提交号>")
    print("当前音乐站版本", app.current().name)
