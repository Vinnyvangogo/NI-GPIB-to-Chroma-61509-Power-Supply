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
