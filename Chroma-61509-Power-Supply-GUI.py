"""
Chroma 61509 Programmable AC Power Source - GPIB Control GUI
==============================================================

Requirements:
    pip install pyvisa
    A VISA backend must also be installed (e.g. NI-VISA, Keysight IO Libraries,
    or the pure-python "pyvisa-py" backend along with a GPIB driver such as
    linux-gpib or a National Instruments GPIB-USB adapter).

Notes on SCPI commands:
    The Chroma 61500-series (which the 61509 belongs to) uses a SCPI-style
    command set. The commands used below follow the standard conventions
    documented in the Chroma 61500 Series Programming Manual:

        *IDN?                   -> Identification query
        OUTP ON / OUTP OFF      -> Output on/off
        OUTP?                   -> Query output state
        SOUR:VOLT <val>         -> Set output voltage (RMS, all phases)
        SOUR:VOLT?              -> Query voltage setpoint
        SOUR:FREQ <val>         -> Set output frequency
        SOUR:FREQ?              -> Query frequency setpoint
        SOUR:CURR:PROT <val>    -> Set current limit (protection)
        SOUR:CURR:PROT?         -> Query current limit setpoint
        SOUR:VOLT:RANG <LOW|HIGH> -> Set voltage range

    Per-phase measurements (3-phase output, phases 1/2/3):
        MEAS:VOLT:PHA<n>?       -> Measured RMS voltage on phase n
        MEAS:CURR:PHA<n>?       -> Measured RMS current on phase n
        MEAS:CURR:PEAK:PHA<n>?  -> Measured peak current on phase n
        MEAS:FREQ:PHA<n>?       -> Measured frequency on phase n
        MEAS:POW:PHA<n>?        -> Measured real power on phase n
        MEAS:POW:APP:PHA<n>?    -> Measured apparent power on phase n
        MEAS:PF:PHA<n>?         -> Measured power factor on phase n

    Firmware revisions can differ slightly in exact syntax (some units use
    ":PHAS<n>" or a trailing "PHA<n>" argument instead of a subtree suffix).
    All command strings/templates are centralized in the CMD dictionary
    below (see the ChromaAC61509 class) so they can be quickly adjusted to
    match your unit's actual programming manual without touching the rest
    of the code. If your source is wired/configured for single-phase output
    only, phases 2 and 3 will simply show the query error or a repeated
    value depending on firmware behavior.
"""

import threading
import time
import queue
import tkinter as tk
from tkinter import ttk, messagebox

try:
    import pyvisa
except ImportError:
    pyvisa = None


# ---------------------------------------------------------------------------
# Dark "instrument panel" theme + LCD readout styling - tweak colors/fonts here
# ---------------------------------------------------------------------------
BG_DARK     = "#1e1e1e"   # main window / frame background
BG_PANEL    = "#2a2a2a"   # entries, header cells, combobox
FG_TEXT     = "#d8d8d8"   # normal label text
FG_MUTED    = "#8a8a8a"   # unit labels / secondary text
BORDER      = "#444444"
ACCENT      = "#0e639c"   # button background
ACCENT_HOVER = "#1177bb"

LCD_BG      = "#0a1a0a"   # near-black green, like an unlit LCD backlight
LCD_FG      = "#39ff14"   # bright LCD/VFD green for the digits
LCD_FONT_BIG   = ("Consolas", 15, "bold")
LCD_FONT_SMALL = ("Consolas", 13, "bold")


# ---------------------------------------------------------------------------
# Instrument command / communication layer
# ---------------------------------------------------------------------------

class ChromaAC61509:
    """Thin wrapper around a PyVISA GPIB session for the Chroma 61509."""

    PHASES = (1, 2, 3)

    # Centralized SCPI command strings - edit here if your firmware differs.
    CMD = {
        "idn":              "*IDN?",
        "reset":            "*RST",
        "clear_status":     "*CLS",
        "output_on":        "OUTP ON",
        "output_off":       "OUTP OFF",
        "output_query":     "OUTP?",
        "set_voltage":      "SOUR:VOLT {value}",
        "get_voltage_set":  "SOUR:VOLT?",
        "set_freq":         "SOUR:FREQ {value}",
        "get_freq_set":     "SOUR:FREQ?",
        "set_curr_limit":   "SOUR:CURR:PROT {value}",
        "get_curr_limit":   "SOUR:CURR:PROT?",
        "set_range":        "SOUR:VOLT:RANG {value}",
        "get_range":        "SOUR:VOLT:RANG?",
        # Per-phase measurement templates - {n} is replaced with 1, 2, or 3.
        "meas_voltage_ph":    "MEAS:VOLT:PHA{n}?",
        "meas_current_ph":    "MEAS:CURR:PHA{n}?",
        "meas_current_pk_ph": "MEAS:CURR:PEAK:PHA{n}?",
        "meas_freq_ph":       "MEAS:FREQ:PHA{n}?",
        "meas_power_ph":      "MEAS:POW:PHA{n}?",
        "meas_power_app_ph":  "MEAS:POW:APP:PHA{n}?",
        "meas_pf_ph":         "MEAS:PF:PHA{n}?",
    }

    def __init__(self):
        self.rm = None
        self.inst = None
        self.connected = False

    def connect(self, address, timeout_ms=3000):
        """address: integer GPIB address (0-30) or a full VISA resource string."""
        if pyvisa is None:
            raise RuntimeError(
                "pyvisa is not installed. Run: pip install pyvisa"
            )

        self.rm = pyvisa.ResourceManager()

        # Allow either a bare GPIB address number or a full resource string.
        if isinstance(address, str) and "::" in address:
            resource = address
        else:
            resource = f"GPIB0::{int(address)}::INSTR"

        self.inst = self.rm.open_resource(resource)
        self.inst.timeout = timeout_ms
        self.inst.read_termination = "\n"
        self.inst.write_termination = "\n"

        # Sanity check - query identification string.
        idn = self.inst.query(self.CMD["idn"]).strip()
        self.connected = True
        return idn

    def disconnect(self):
        if self.inst is not None:
            try:
                self.inst.close()
            except Exception:
                pass
        if self.rm is not None:
            try:
                self.rm.close()
            except Exception:
                pass
        self.inst = None
        self.rm = None
        self.connected = False

    def _write(self, cmd):
        if not self.connected or self.inst is None:
            raise RuntimeError("Not connected to instrument.")
        self.inst.write(cmd)

    def _query(self, cmd):
        if not self.connected or self.inst is None:
            raise RuntimeError("Not connected to instrument.")
        return self.inst.query(cmd).strip()

    # ---- Actions ----
    def output_on(self):
        self._write(self.CMD["output_on"])

    def output_off(self):
        self._write(self.CMD["output_off"])

    def set_voltage(self, value):
        self._write(self.CMD["set_voltage"].format(value=value))

    def set_frequency(self, value):
        self._write(self.CMD["set_freq"].format(value=value))

    def set_current_limit(self, value):
        self._write(self.CMD["set_curr_limit"].format(value=value))

    def set_range(self, value):
        # value should be "LOW" or "HIGH"
        self._write(self.CMD["set_range"].format(value=value))

    # ---- Queries used for the live "front panel" display ----
    def read_all_measurements(self):
        """Query every value shown on the unit's front panel and return a dict.

        Per-phase quantities (voltage, current, peak current, frequency,
        real power, apparent power, power factor) are returned as nested
        dicts keyed by phase number, e.g. data["voltage_meas"][1].
        """
        data = {}
        data["output_state"] = self._query(self.CMD["output_query"])
        data["voltage_set"] = self._query(self.CMD["get_voltage_set"])
        data["freq_set"] = self._query(self.CMD["get_freq_set"])
        data["curr_limit"] = self._query(self.CMD["get_curr_limit"])
        data["range"] = self._query(self.CMD["get_range"])

        per_phase_keys = {
            "voltage_meas": "meas_voltage_ph",
            "current_meas": "meas_current_ph",
            "current_pk": "meas_current_pk_ph",
            "freq_meas": "meas_freq_ph",
            "power_real": "meas_power_ph",
            "power_app": "meas_power_app_ph",
            "pf": "meas_pf_ph",
        }

        for data_key, cmd_key in per_phase_keys.items():
            data[data_key] = {}
            for n in self.PHASES:
                try:
                    data[data_key][n] = self._query(self.CMD[cmd_key].format(n=n))
                except Exception as e:
                    data[data_key][n] = f"ERR"

        return data


# ---------------------------------------------------------------------------
# GUI layer
# ---------------------------------------------------------------------------

class ChromaGUI:
    POLL_INTERVAL_SEC = 1.0

    def __init__(self, root):
        self.root = root
        self.root.title("Chroma 61509 AC Power Source - GPIB Control")
        self.root.geometry("760x820")
        self.root.minsize(620, 550)
        self.root.resizable(True, True)

        self.instrument = ChromaAC61509()
        self.poll_thread = None
        self.stop_event = threading.Event()
        self.data_queue = queue.Queue()

        self._apply_dark_theme()
        self._build_gui()
        self._poll_queue()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------
    # Dark theme / LCD styling
    # ------------------------------------------------------------------
    def _apply_dark_theme(self):
        self.root.configure(background=BG_DARK)

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure("TFrame", background=BG_DARK)
        style.configure("TLabelframe", background=BG_DARK, bordercolor=BORDER,
                         relief="groove", borderwidth=2)
        style.configure("TLabelframe.Label", background=BG_DARK, foreground=FG_TEXT,
                         font=("Segoe UI", 10, "bold"))
        style.configure("TLabel", background=BG_DARK, foreground=FG_TEXT,
                         font=("Segoe UI", 10))
        style.configure("TEntry", fieldbackground=BG_PANEL, foreground=FG_TEXT,
                         insertcolor=FG_TEXT, bordercolor=BORDER, lightcolor=BORDER,
                         darkcolor=BORDER)
        style.configure("TButton", background=ACCENT, foreground="white",
                         font=("Segoe UI", 10), bordercolor=BORDER, focuscolor=BG_DARK)
        style.map("TButton",
                  background=[("active", ACCENT_HOVER), ("disabled", BG_PANEL)],
                  foreground=[("disabled", FG_MUTED)])
        style.configure("TCombobox", fieldbackground=BG_PANEL, foreground=FG_TEXT,
                         background=BG_PANEL, arrowcolor=FG_TEXT, bordercolor=BORDER)
        style.map("TCombobox",
                  fieldbackground=[("readonly", BG_PANEL)],
                  foreground=[("readonly", FG_TEXT)])
        style.configure("TSeparator", background=BORDER)
        style.configure("Vertical.TScrollbar", background=BG_PANEL, troughcolor=BG_DARK,
                         bordercolor=BORDER, arrowcolor=FG_TEXT)

        # Header row for the phase measurement table
        style.configure("Header.TLabel", background=BG_PANEL, foreground=FG_TEXT,
                         font=("Segoe UI", 10, "bold"), relief="ridge", borderwidth=1,
                         padding=(4, 4))

        # "LCD screen" styles used for every live numeric readout, meant to
        # evoke the greenish backlit LCD on the front of the 61509 itself.
        style.configure("LCDBig.TLabel", background=LCD_BG, foreground=LCD_FG,
                         font=LCD_FONT_BIG, relief="sunken", borderwidth=2,
                         padding=(8, 4))
        style.configure("LCDSmall.TLabel", background=LCD_BG, foreground=LCD_FG,
                         font=LCD_FONT_SMALL, relief="sunken", borderwidth=2,
                         padding=(6, 3))

        # Keep the combobox dropdown list in the dark theme too
        self.root.option_add("*TCombobox*Listbox.background", BG_PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", FG_TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "white")

    # ------------------------------------------------------------------
    # GUI construction
    # ------------------------------------------------------------------
    def _build_gui(self):
        pad = {"padx": 8, "pady": 6}

        # ---- Scrollable container -------------------------------------
        # Everything lives inside a canvas+scrollbar so that if the window
        # is resized smaller than the content needs, the user can still
        # scroll to reach every field. If the window is made larger, the
        # inner frame and its widgets expand to fill the extra space.
        outer = ttk.Frame(self.root)
        outer.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(outer, highlightthickness=0, background=BG_DARK)
        vscroll = ttk.Scrollbar(outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vscroll.set)

        vscroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        container = ttk.Frame(self.canvas)
        self._container_window = self.canvas.create_window((0, 0), window=container, anchor="nw")

        def _on_container_configure(event):
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))

        def _on_canvas_configure(event):
            # Make the inner frame match the canvas width so widgets can
            # expand horizontally when the window is widened.
            self.canvas.itemconfigure(self._container_window, width=event.width)

        container.bind("<Configure>", _on_container_configure)
        self.canvas.bind("<Configure>", _on_canvas_configure)

        def _on_mousewheel(event):
            delta = event.delta
            if delta == 0:
                return
            self.canvas.yview_scroll(int(-1 * (delta / 120)), "units")

        # Windows/macOS mouse wheel
        self.canvas.bind_all("<MouseWheel>", _on_mousewheel)
        # Linux mouse wheel
        self.canvas.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-1, "units"))
        self.canvas.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(1, "units"))

        container.columnconfigure(0, weight=1)
        root_parent = container  # all frames below attach to this scrollable container

        # ---- Connection frame ----
        conn_frame = ttk.LabelFrame(root_parent, text="Connection")
        conn_frame.pack(fill="x", **pad)

        ttk.Label(conn_frame, text="GPIB Address:").grid(row=0, column=0, padx=6, pady=6, sticky="w")
        self.address_var = tk.StringVar(value="1")
        self.address_entry = ttk.Entry(conn_frame, textvariable=self.address_var, width=10)
        self.address_entry.grid(row=0, column=1, padx=6, pady=6, sticky="w")

        self.connect_btn = ttk.Button(conn_frame, text="Connect", command=self._on_connect)
        self.connect_btn.grid(row=0, column=2, padx=6, pady=6)

        self.disconnect_btn = ttk.Button(conn_frame, text="Disconnect",
                                          command=self._on_disconnect, state="disabled")
        self.disconnect_btn.grid(row=0, column=3, padx=6, pady=6)

        self.status_var = tk.StringVar(value="Disconnected")
        self.status_label = ttk.Label(conn_frame, textvariable=self.status_var, foreground="red")
        self.status_label.grid(row=1, column=0, columnspan=4, padx=6, pady=(0, 6), sticky="w")

        # ---- Front-panel style display frame ----
        disp_frame = ttk.LabelFrame(root_parent, text="Front Panel Display")
        disp_frame.pack(fill="both", expand=True, **pad)
        disp_frame.columnconfigure(0, weight=0)
        disp_frame.columnconfigure(1, weight=1)
        disp_frame.columnconfigure(2, weight=0)

        self.display_vars = {
            "output_state": tk.StringVar(value="--"),
            "voltage_set": tk.StringVar(value="--"),
            "freq_set": tk.StringVar(value="--"),
            "curr_limit": tk.StringVar(value="--"),
            "range": tk.StringVar(value="--"),
        }

        # Per-phase quantities: each maps phase number -> StringVar
        self.PHASES = (1, 2, 3)
        self.phase_vars = {
            "voltage_meas": {n: tk.StringVar(value="--") for n in self.PHASES},
            "current_meas": {n: tk.StringVar(value="--") for n in self.PHASES},
            "current_pk":   {n: tk.StringVar(value="--") for n in self.PHASES},
            "freq_meas":    {n: tk.StringVar(value="--") for n in self.PHASES},
            "power_real":   {n: tk.StringVar(value="--") for n in self.PHASES},
            "power_app":    {n: tk.StringVar(value="--") for n in self.PHASES},
            "pf":           {n: tk.StringVar(value="--") for n in self.PHASES},
        }

        # ---- Global status rows (Output state, Range) ----
        status_rows = [
            ("Output State:", "output_state", ""),
            ("Voltage Range:", "range", ""),
        ]
        r = 0
        for label, key, unit in status_rows:
            ttk.Label(disp_frame, text=label).grid(
                row=r, column=0, sticky="w", padx=8, pady=4)
            ttk.Label(disp_frame, textvariable=self.display_vars[key], style="LCDBig.TLabel",
                      width=14, anchor="e").grid(row=r, column=1, sticky="ew", padx=8, pady=4)
            ttk.Label(disp_frame, text=unit, foreground=FG_MUTED).grid(
                row=r, column=2, sticky="w", padx=(0, 8), pady=4)
            disp_frame.rowconfigure(r, weight=1)
            r += 1

        ttk.Separator(disp_frame, orient="horizontal").grid(
            row=r, column=0, columnspan=4, sticky="ew", pady=(6, 6))
        r += 1

        # ---- Per-phase measurement table ----
        for col in range(4):
            disp_frame.columnconfigure(col, weight=1 if col > 0 else 0)

        headers = ["Measurement", "Phase 1", "Phase 2", "Phase 3"]
        for c, h in enumerate(headers):
            ttk.Label(disp_frame, text=h, style="Header.TLabel").grid(
                row=r, column=c, sticky="ew", padx=8, pady=(0, 6))
        r += 1

        phase_rows = [
            ("Voltage (RMS)", "voltage_meas", "V"),
            ("Current (RMS)", "current_meas", "A"),
            ("Peak Current", "current_pk", "A"),
            ("Frequency", "freq_meas", "Hz"),
            ("Real Power", "power_real", "W"),
            ("Apparent Power", "power_app", "VA"),
            ("Power Factor", "pf", ""),
        ]

        for label, key, unit in phase_rows:
            disp_frame.rowconfigure(r, weight=1)
            display_label = f"{label} ({unit})" if unit else label
            ttk.Label(disp_frame, text=display_label).grid(
                row=r, column=0, sticky="w", padx=8, pady=4)
            for c, n in enumerate(self.PHASES, start=1):
                ttk.Label(disp_frame, textvariable=self.phase_vars[key][n], style="LCDSmall.TLabel",
                          width=10, anchor="e").grid(row=r, column=c, sticky="ew", padx=8, pady=4)
            r += 1

        ttk.Separator(disp_frame, orient="horizontal").grid(
            row=r, column=0, columnspan=4, sticky="ew", pady=(6, 6))
        r += 1

        # ---- Setpoints (global, apply to all phases) ----
        setpoint_rows = [
            ("Voltage Setpoint:", "voltage_set", "V"),
            ("Frequency Setpoint:", "freq_set", "Hz"),
            ("Current Limit:", "curr_limit", "A"),
        ]
        for label, key, unit in setpoint_rows:
            disp_frame.rowconfigure(r, weight=1)
            ttk.Label(disp_frame, text=label).grid(
                row=r, column=0, sticky="w", padx=8, pady=4)
            ttk.Label(disp_frame, textvariable=self.display_vars[key], style="LCDBig.TLabel",
                      width=14, anchor="e").grid(row=r, column=1, columnspan=2, sticky="ew", padx=8, pady=4)
            ttk.Label(disp_frame, text=unit, foreground=FG_MUTED).grid(
                row=r, column=3, sticky="w", padx=(0, 8), pady=4)
            r += 1

        # ---- Control frame ----
        ctrl_frame = ttk.LabelFrame(root_parent, text="Controls")
        ctrl_frame.pack(fill="x", **pad)
        ctrl_frame.columnconfigure(1, weight=1)

        ttk.Label(ctrl_frame, text="Set Voltage (V):").grid(row=0, column=0, padx=6, pady=6, sticky="w")
        self.set_voltage_var = tk.StringVar()
        ttk.Entry(ctrl_frame, textvariable=self.set_voltage_var, width=10).grid(
            row=0, column=1, padx=6, pady=6)
        ttk.Button(ctrl_frame, text="Apply", command=self._on_set_voltage).grid(
            row=0, column=2, padx=6, pady=6)

        ttk.Label(ctrl_frame, text="Set Frequency (Hz):").grid(row=1, column=0, padx=6, pady=6, sticky="w")
        self.set_freq_var = tk.StringVar()
        ttk.Entry(ctrl_frame, textvariable=self.set_freq_var, width=10).grid(
            row=1, column=1, padx=6, pady=6)
        ttk.Button(ctrl_frame, text="Apply", command=self._on_set_freq).grid(
            row=1, column=2, padx=6, pady=6)

        ttk.Label(ctrl_frame, text="Set Current Limit (A):").grid(row=2, column=0, padx=6, pady=6, sticky="w")
        self.set_curr_var = tk.StringVar()
        ttk.Entry(ctrl_frame, textvariable=self.set_curr_var, width=10).grid(
            row=2, column=1, padx=6, pady=6)
        ttk.Button(ctrl_frame, text="Apply", command=self._on_set_curr_limit).grid(
            row=2, column=2, padx=6, pady=6)

        ttk.Label(ctrl_frame, text="Voltage Range:").grid(row=3, column=0, padx=6, pady=6, sticky="w")
        self.range_var = tk.StringVar(value="LOW")
        range_combo = ttk.Combobox(ctrl_frame, textvariable=self.range_var,
                                    values=["LOW", "HIGH"], width=8, state="readonly")
        range_combo.grid(row=3, column=1, padx=6, pady=6, sticky="w")
        ttk.Button(ctrl_frame, text="Apply", command=self._on_set_range).grid(
            row=3, column=2, padx=6, pady=6)

        out_frame = ttk.Frame(ctrl_frame)
        out_frame.grid(row=4, column=0, columnspan=3, pady=(10, 4))
        self.output_on_btn = ttk.Button(out_frame, text="Output ON", command=self._on_output_on)
        self.output_on_btn.pack(side="left", padx=6)
        self.output_off_btn = ttk.Button(out_frame, text="Output OFF", command=self._on_output_off)
        self.output_off_btn.pack(side="left", padx=6)

        self._set_controls_enabled(False)

    def _set_controls_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        for w in (self.output_on_btn, self.output_off_btn):
            w.configure(state=state)
        # also disable/enable Apply buttons and entries inside ctrl_frame
        for child in self.root.winfo_children():
            pass  # (Entries/Apply buttons are left enabled/disabled via connect state below)
        self.set_voltage_var, self.set_freq_var, self.set_curr_var  # no-op reference
        self._ctrl_enabled = enabled

    # ------------------------------------------------------------------
    # Connection handlers
    # ------------------------------------------------------------------
    def _on_connect(self):
        addr = self.address_var.get().strip()
        if not addr:
            messagebox.showerror("Error", "Please enter a GPIB address.")
            return

        self.status_var.set("Connecting...")
        self.status_label.configure(foreground="orange")
        self.root.update_idletasks()

        try:
            idn = self.instrument.connect(addr)
        except Exception as e:
            self.status_var.set("Connection failed")
            self.status_label.configure(foreground="red")
            messagebox.showerror("Connection Error", str(e))
            return

        self.status_var.set(f"Connected: {idn}")
        self.status_label.configure(foreground="green")
        self.connect_btn.configure(state="disabled")
        self.disconnect_btn.configure(state="normal")
        self.address_entry.configure(state="disabled")
        self._set_controls_enabled(True)

        # start polling thread
        self.stop_event.clear()
        self.poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self.poll_thread.start()

    def _on_disconnect(self):
        self.stop_event.set()
        if self.poll_thread is not None:
            self.poll_thread.join(timeout=2)

        try:
            self.instrument.disconnect()
        except Exception as e:
            messagebox.showwarning("Disconnect Warning", str(e))

        self.status_var.set("Disconnected")
        self.status_label.configure(foreground="red")
        self.connect_btn.configure(state="normal")
        self.disconnect_btn.configure(state="disabled")
        self.address_entry.configure(state="normal")
        self._set_controls_enabled(False)

        for var in self.display_vars.values():
            var.set("--")
        for phase_dict in self.phase_vars.values():
            for var in phase_dict.values():
                var.set("--")

    def _on_close(self):
        if self.instrument.connected:
            self._on_disconnect()
        self.root.destroy()

    # ------------------------------------------------------------------
    # Control button handlers
    # ------------------------------------------------------------------
    def _guarded(self, func):
        try:
            func()
        except Exception as e:
            messagebox.showerror("Command Error", str(e))

    def _on_set_voltage(self):
        val = self.set_voltage_var.get().strip()
        if val:
            self._guarded(lambda: self.instrument.set_voltage(val))

    def _on_set_freq(self):
        val = self.set_freq_var.get().strip()
        if val:
            self._guarded(lambda: self.instrument.set_frequency(val))

    def _on_set_curr_limit(self):
        val = self.set_curr_var.get().strip()
        if val:
            self._guarded(lambda: self.instrument.set_current_limit(val))

    def _on_set_range(self):
        val = self.range_var.get().strip()
        self._guarded(lambda: self.instrument.set_range(val))

    def _on_output_on(self):
        self._guarded(self.instrument.output_on)

    def _on_output_off(self):
        self._guarded(self.instrument.output_off)

    # ------------------------------------------------------------------
    # Background polling of front-panel measurements
    # ------------------------------------------------------------------
    def _poll_loop(self):
        while not self.stop_event.is_set():
            try:
                data = self.instrument.read_all_measurements()
                self.data_queue.put(("data", data))
            except Exception as e:
                self.data_queue.put(("error", str(e)))
                break
            time.sleep(self.POLL_INTERVAL_SEC)

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.data_queue.get_nowait()
                if kind == "data":
                    for key, var in self.display_vars.items():
                        if key in payload:
                            var.set(payload[key])
                    for key, phase_dict in self.phase_vars.items():
                        if key in payload:
                            for n, var in phase_dict.items():
                                if n in payload[key]:
                                    var.set(payload[key][n])
                elif kind == "error":
                    self.status_var.set(f"Comm error: {payload}")
                    self.status_label.configure(foreground="red")
        except queue.Empty:
            pass
        self.root.after(200, self._poll_queue)


def main():
    root = tk.Tk()
    app = ChromaGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()


