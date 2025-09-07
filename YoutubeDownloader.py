import os
import sys
import tempfile
import threading
import shutil
from tkinter import Tk, StringVar, IntVar, BooleanVar, END, LEFT, RIGHT, BOTH, X, Y, DISABLED, NORMAL
from tkinter import messagebox, filedialog
from tkinter import ttk

# You need: pip install yt-dlp
from yt_dlp import YoutubeDL


class YouTubeDownloaderGUI:
    def __init__(self, root: Tk):
        self.root = root
        self.root.title("YouTube Downloader (MP4 / MP3)")
        self.root.minsize(560, 360)

        # --- State ---
        self.url_var = StringVar()
        self.format_var = StringVar(value="mp4")  # 'mp4' or 'mp3'
        self.qualities = []         # list of (label, yt_dlp_format_selector_string)
        self.selected_quality = StringVar(value="Best available (auto)")
        self.video_title = None
        self.is_fetching = BooleanVar(value=False)
        self.is_downloading = BooleanVar(value=False)

        # --- UI ---
        self._build_ui()

    # ---------------- UI LAYOUT ----------------
    def _build_ui(self):
        pad = 10

        # URL Frame
        url_frame = ttk.LabelFrame(self.root, text="1) Paste YouTube link")
        url_frame.pack(fill=X, padx=pad, pady=(pad, 6))

        url_entry = ttk.Entry(url_frame, textvariable=self.url_var, font=("Segoe UI", 11))
        url_entry.pack(fill=X, padx=pad, pady=(8, 8))
        url_entry.focus_set()

        # Format Frame
        fmt_frame = ttk.LabelFrame(self.root, text="2) Choose format")
        fmt_frame.pack(fill=X, padx=pad, pady=6)

        row = ttk.Frame(fmt_frame)
        row.pack(fill=X, padx=pad, pady=8)

        rb_mp4 = ttk.Radiobutton(row, text="MP4 (video)", value="mp4", variable=self.format_var, command=self._on_format_change)
        rb_mp3 = ttk.Radiobutton(row, text="MP3 (audio only)", value="mp3", variable=self.format_var, command=self._on_format_change)
        rb_mp4.pack(side=LEFT, padx=(0, 12))
        rb_mp3.pack(side=LEFT)

        # Quality frame (MP4 only)
        self.q_frame = ttk.Frame(fmt_frame)
        self.q_frame.pack(fill=X, padx=pad, pady=(4, 10))

        q_lbl = ttk.Label(self.q_frame, text="MP4 Quality:")
        q_lbl.pack(side=LEFT)

        self.q_combo = ttk.Combobox(self.q_frame, textvariable=self.selected_quality, state="readonly", width=30)
        self.q_combo["values"] = ["Best available (auto)"]
        self.q_combo.current(0)
        self.q_combo.pack(side=LEFT, padx=(8, 8))

        self.fetch_btn = ttk.Button(self.q_frame, text="Fetch available qualities", command=self._fetch_qualities_threaded)
        self.fetch_btn.pack(side=LEFT)

        # Progress Frame
        prog_frame = ttk.LabelFrame(self.root, text="3) Download")
        prog_frame.pack(fill=X, padx=pad, pady=6)

        b_row = ttk.Frame(prog_frame)
        b_row.pack(fill=X, padx=pad, pady=(10, 8))

        self.dl_btn = ttk.Button(b_row, text="Download", command=self._download_threaded)
        self.dl_btn.pack(side=LEFT)

        self.status_lbl = ttk.Label(b_row, text="Idle")
        self.status_lbl.pack(side=LEFT, padx=(12, 0))

        p_row = ttk.Frame(prog_frame)
        p_row.pack(fill=X, padx=pad, pady=(0, 12))

        self.progress = ttk.Progressbar(p_row, orient="horizontal", mode="determinate")
        self.progress.pack(fill=X)

        # Info Frame
        info_frame = ttk.LabelFrame(self.root, text="Notes")
        info_frame.pack(fill=BOTH, expand=True, padx=pad, pady=(6, pad))

        info_text = (
            "• MP4 qualities are based on what the YouTube video actually provides.\n"
            "• MP3 conversion requires FFmpeg to be installed and available on your system PATH.\n"
            "• After the file finishes downloading, you'll be asked where to save it."
        )
        ttk.Label(info_frame, text=info_text, justify="left").pack(fill=X, padx=pad, pady=8)

        self._on_format_change()  # set initial enabled/disabled state

    # ---------------- HELPERS ----------------
    def _ui_busy(self, busy: bool):
        # Enable/disable main controls while working
        state = DISABLED if busy else NORMAL
        for w in [self.fetch_btn, self.dl_btn]:
            w.config(state=state)

    def _on_format_change(self):
        fmt = self.format_var.get()
        is_mp4 = (fmt == "mp4")
        # Toggle quality UI visibility
        for child in self.q_frame.winfo_children():
            child_state = NORMAL if is_mp4 else DISABLED
            try:
                child.config(state=child_state)
            except Exception:
                pass
        self.q_combo.config(state="readonly" if is_mp4 else DISABLED)

    def _validate_url(self) -> bool:
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("Missing URL", "Please paste a YouTube link first.")
            return False
        if "youtube.com" not in url and "youtu.be" not in url:
            # Allow anyway, yt-dlp supports many sites, but warn.
            return messagebox.askyesno("Unusual Link",
                                       "This doesn’t look like a YouTube URL. Try anyway?")
        return True

    def _fetch_qualities_threaded(self):
        if not self._validate_url():
            return
        if self.is_fetching.get():
            return
        self.is_fetching.set(True)
        self._ui_busy(True)
        self.status_lbl.config(text="Fetching formats...")
        t = threading.Thread(target=self._fetch_qualities, daemon=True)
        t.start()

    def _fetch_qualities(self):
        try:
            url = self.url_var.get().strip()
            ydl_opts = {"quiet": True, "skip_download": True}
            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
            self.video_title = info.get("title") or "video"

            # Build a sorted list of available MP4 video options by height (descending)
            formats = info.get("formats", [])
            mp4_video_formats = []
            for f in formats:
                if f.get("vcodec") != "none" and f.get("ext") in ("mp4", "m4v"):
                    height = f.get("height")
                    if height:
                        mp4_video_formats.append((height, f))

            # Unique heights, sorted high -> low
            unique_heights = sorted({h for h, _ in mp4_video_formats}, reverse=True)

            # Prepare entries for combobox:
            # For a given height H, we'll try bestvideo[height=H]+bestaudio (mp4/m4a), then fallback to best progressive mp4 of that height.
            new_values = ["Best available (auto)"]
            self.qualities = [("Best available (auto)", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best")]

            for h in unique_heights:
                label = f"{h}p"
                # Selector string tries DASH first, then progressive fallback at height h
                selector = f"bestvideo[ext=mp4][height={h}]+bestaudio[ext=m4a]/best[ext=mp4][height={h}]"
                new_values.append(label)
                self.qualities.append((label, selector))

            def update_combo():
                self.q_combo["values"] = new_values
                self.q_combo.current(0)
                self.status_lbl.config(text=f"Found {len(unique_heights)} MP4 qualities for “{self.video_title}”.")
            self.root.after(0, update_combo)
        except Exception as e:
            self.root.after(0, lambda: messagebox.showerror("Error fetching formats", str(e)))
            self.root.after(0, lambda: self.status_lbl.config(text="Failed to fetch formats"))
        finally:
            self.root.after(0, lambda: (self._ui_busy(False), self.is_fetching.set(False)))

    def _download_threaded(self):
        if not self._validate_url():
            return
        if self.is_downloading.get():
            return
        self.is_downloading.set(True)
        self._ui_busy(True)
        self.progress["value"] = 0
        self.status_lbl.config(text="Starting download...")
        t = threading.Thread(target=self._download, daemon=True)
        t.start()

    # Progress hook from yt-dlp
    def _progress_hook(self, d):
        if d["status"] == "downloading":
            # d.get('_percent_str') example: ' 12.3%'
            try:
                p = d.get("_percent_str", "").strip().replace("%", "")
                p = float(p)
                self.root.after(0, lambda: self.progress.config(value=p))
                sp = d.get("speed")
                eta = d.get("eta")
                msg = f"Downloading… {p:.1f}%"
                if sp:
                    msg += f" at {self._human_readable_rate(sp)}"
                if eta:
                    msg += f" | ETA {eta}s"
                self.root.after(0, lambda: self.status_lbl.config(text=msg))
            except Exception:
                pass
        elif d["status"] == "finished":
            self.root.after(0, lambda: (self.progress.config(value=100), self.status_lbl.config(text="Processing…")))
        elif d["status"] == "error":
            self.root.after(0, lambda: self.status_lbl.config(text="Error during download"))

    @staticmethod
    def _human_readable_rate(bps):
        # bps is bytes/sec; show MB/s if large, else KB/s
        try:
            bps = float(bps)
            if bps >= 1024 ** 2:
                return f"{bps / (1024**2):.2f} MB/s"
            elif bps >= 1024:
                return f"{bps / 1024:.2f} KB/s"
            else:
                return f"{bps:.0f} B/s"
        except Exception:
            return "—"

    def _download(self):
        temp_dir = tempfile.mkdtemp(prefix="yt_dl_")
        url = self.url_var.get().strip()
        fmt = self.format_var.get()

        # Determine format selector
        if fmt == "mp4":
            # Look up selected quality’s selector; default to best available
            selector = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
            chosen_label = self.selected_quality.get()
            for label, sel in self.qualities:
                if label == chosen_label:
                    selector = sel
                    break

            outtmpl = os.path.join(temp_dir, "%(title)s.%(ext)s")
            ydl_opts = {
                "format": selector,
                "outtmpl": outtmpl,
                "merge_output_format": "mp4",  # ensure final is mp4 when merging
                "noplaylist": True,
                "progress_hooks": [self._progress_hook],
                "quiet": True,
                "nopart": True,
            }
        else:  # mp3
            outtmpl = os.path.join(temp_dir, "%(title)s.%(ext)s")
            ydl_opts = {
                "format": "bestaudio/best",
                "outtmpl": outtmpl,
                "noplaylist": True,
                "progress_hooks": [self._progress_hook],
                "quiet": True,
                "nopart": True,
                "postprocessors": [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": "192",
                    }
                ],
            }

        final_path = None
        try:
            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                # Compute expected output filename
                # For MP3, yt-dlp changes extension to .mp3
                # For MP4, it's the merged file (mp4)
                title = info.get("title") or "video"
                if fmt == "mp4":
                    expected_ext = "mp4"
                else:
                    expected_ext = "mp3"

                # Find the file in temp_dir (safer in case title contains special chars)
                candidate = None
                for fn in os.listdir(temp_dir):
                    if fn.lower().endswith("." + expected_ext):
                        # Pick the newest file as the candidate
                        fp = os.path.join(temp_dir, fn)
                        if candidate is None or os.path.getmtime(fp) > os.path.getmtime(candidate):
                            candidate = fp

                if not candidate:
                    raise RuntimeError("Could not locate the downloaded file in the temp directory.")

                # Prompt user where to save AFTER download (as requested)
                default_name = os.path.basename(candidate)
                save_path = filedialog.asksaveasfilename(
                    title="Save downloaded file as…",
                    defaultextension=f".{expected_ext}",
                    initialfile=default_name,
                    filetypes=[("MP4 video", "*.mp4"), ("MP3 audio", "*.mp3"), ("All files", "*.*")]
                )
                if not save_path:
                    raise RuntimeError("Save canceled by user.")

                # Move file to chosen location (overwrite if exists)
                # On Windows, need to remove existing file to avoid errors
                if os.path.exists(save_path):
                    try:
                        os.remove(save_path)
                    except Exception:
                        pass

                shutil.move(candidate, save_path)
                final_path = save_path

                self.root.after(0, lambda: self.status_lbl.config(text="Done."))
                self.root.after(0, lambda: messagebox.showinfo("Success", f"Saved to:\n{save_path}"))

        except Exception as e:
            self.root.after(0, lambda: messagebox.showerror("Download error", str(e)))
            self.root.after(0, lambda: self.status_lbl.config(text="Download failed"))
        finally:
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception:
                pass
            self.root.after(0, lambda: (self._ui_busy(False), self.is_downloading.set(False)))

    # --------------- App runner ---------------
    def run(self):
        self.root.mainloop()


def main():
        root = Tk()
        # Use a nicer looking theme if available
        try:
            style = ttk.Style()
            if sys.platform == "win32":
                style.theme_use("vista")
            else:
                style.theme_use("clam")
        except Exception:
            pass

        app = YouTubeDownloaderGUI(root)
        app.run()


if __name__ == "__main__":
    main()
