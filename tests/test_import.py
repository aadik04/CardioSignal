import numpy as np
import pytest
import wfdb

from research_engine.core import DataImportError, InvalidSignalError, SamplingError
from research_engine.data import list_records, load_csv, load_wfdb


def csv_bytes(header, rows):
    return "\n".join([header, *(",".join(map(str, row)) for row in rows)]).encode()


def timed(fs, n=2000, decimals=6, drop=None, header="time_s,ecg (mV)"):
    t = np.arange(n) / fs
    if drop is not None:
        t = np.delete(t, drop)
    return csv_bytes(header, [(f"{v:.{decimals}f}", i % 5) for i, v in enumerate(t)])


class TestCsv:
    @pytest.mark.parametrize(("fs", "decimals"), [
        (360, 3), (360, 6), (250, 3), (500, 4), (1000, 3)])
    def test_sampling_frequency_from_time(self, fs, decimals):
        recording = load_csv(timed(fs, decimals=decimals), name="x")
        assert recording.fs == fs
        assert recording.channel_names == ("ecg",)
        assert recording.units == ("mV",)

    @pytest.mark.parametrize(("comment", "origin"), [
        (b"# origin: synthetic\n", "synthetic"),
        (b"# origin: synthetic\r\n", "synthetic"),
        (b"# origin: measured\n", "measured"),
        (b"# not of origin: synthetic\n", "measured"),
        (b"", "measured")])
    def test_origin_is_measured_unless_marked(self, comment, origin):
        assert load_csv(comment + timed(360), name="x").origin == origin

    def test_non_integer_rate_is_not_rounded_away(self):
        assert load_csv(timed(359.5, n=20000), name="x").fs == pytest.approx(359.5, rel=1e-6)

    @pytest.mark.parametrize("drop", [1, 1000, 1997])
    @pytest.mark.parametrize("decimals", [3, 6])
    def test_a_single_missing_sample_is_detected(self, drop, decimals):
        with pytest.raises(SamplingError, match="not uniformly sampled"):
            load_csv(timed(360, drop=drop, decimals=decimals), name="x")

    def test_random_jitter_is_detected(self):
        t = np.arange(1000) / 360 + np.random.default_rng(0).uniform(-3e-4, 3e-4, 1000)
        with pytest.raises(SamplingError):
            load_csv(csv_bytes("time_s,ecg", [(repr(float(v)), 1) for v in t]), name="x")

    def test_sampling_frequency_is_never_assumed(self):
        with pytest.raises(SamplingError, match="must be entered"):
            load_csv(csv_bytes("ecg", [(1,), (2,), (3,)]), name="x")

    def test_ambiguous_time_unit_is_never_assumed(self):
        content = csv_bytes("time,ecg", [(4 * i, i) for i in range(50)])
        with pytest.raises(SamplingError, match="unit is not stated"):
            load_csv(content, name="x")
        assert load_csv(content, name="x", time_unit="ms").fs == 250

    def test_contradictions_are_refused(self):
        with pytest.raises(SamplingError, match="contradicts"):
            load_csv(timed(360), name="x", fs=500)
        with pytest.raises(SamplingError, match="says the time unit"):
            load_csv(timed(360), name="x", time_unit="ms")

    def test_headerless_file_and_unknown_units(self):
        recording = load_csv(b"1,2\n3,4\n5,6\n", name="x", fs=100)
        assert recording.signals.tolist() == [[1, 2], [3, 4], [5, 6]]
        assert recording.units == ("unknown", "unknown")

    def test_missing_cells_become_nan(self):
        recording = load_csv(b"ecg,b\n1,1\n,2\nNaN,3\n4,4\n", name="x", fs=100)
        assert np.isnan(recording.signals[1:3, 0]).all()
        assert np.isfinite(recording.signals[:, 1]).all()

    @pytest.mark.parametrize(("content", "message"), [
        (b"ecg\n1\ntwo\n3\n", "not a number"),
        (b"a,b\n1,2\n3\n4,5\n", "column"),
        (b"\xff\xfe\x00\x01", "CSV"),
        (b"", "fewer than two"),
        (b"ecg\n1\n", "fewer than two"),
        (b"ecg\n1\ninf\n2\n", "infinite"),
        (b"a,b\n1,\n2,\n3,\n", "no numbers"),
    ])
    def test_malformed_files(self, content, message):
        with pytest.raises(DataImportError, match=message):
            load_csv(content, name="x", fs=100)

    def test_values_time_and_shape_are_preserved(self):
        rows = [(f"{i / 250:.3f}", repr(0.1 * i), repr(-1e-3 * i)) for i in range(500)]
        recording = load_csv(csv_bytes("time_s,I (mV),II (mV)", rows), name="x")
        assert recording.signals.shape == (500, 2)
        assert recording.signals[:, 0].tolist() == [0.1 * i for i in range(500)]
        assert recording.signals[:, 1].tolist() == [-1e-3 * i for i in range(500)]
        assert recording.times() == pytest.approx(np.arange(500) / 250, abs=1e-15)
        with pytest.raises(ValueError, match="read-only"):
            recording.signals[0, 0] = 1.0

    def test_start_time_and_comments_are_kept(self):
        rows = [(f"{5 + i / 250:.3f}", i % 5) for i in range(500)]
        content = b"# lead placement: chest\n# device 7\n" + csv_bytes("time_s,ecg (mV)", rows)
        recording = load_csv(content, name="x")
        assert recording.start_time_s == 5.0
        assert recording.times()[0] == 0.0
        assert recording.metadata["comments"] == ["lead placement: chest", "device 7"]

    def test_missing_metadata_stays_missing(self):
        recording = load_csv(b"1\n2\n3\n", name="x", fs=250)
        assert recording.units == ("unknown",)
        assert recording.start_time_s is None
        assert recording.metadata == {}
        assert recording.annotations is None

    @pytest.mark.parametrize("entered", ["mV", "MV"])
    def test_contradicting_amplitude_units_are_refused(self, entered):
        with pytest.raises(DataImportError, match="does not convert"):
            load_csv(timed(360, header="time_s,ecg (uV)"), name="x", units=entered)

    @pytest.mark.parametrize("entered", ["uV", "UV", "\u00b5V", "\u03bcV"])
    def test_spellings_of_one_unit_agree(self, entered):
        recording = load_csv(timed(360, header="time_s,ecg (uV)"), name="x", units=entered)
        assert recording.units == (entered,)

    def test_two_samples_are_the_shortest_recording(self):
        recording = load_csv(b"1\n2\n", name="x", fs=250)
        assert (recording.n_samples, recording.duration_s) == (2, 0.008)

    def test_doubtful_signals_are_reported(self):
        content = b"flat,gap\n" + b"0,1\n0,\n0,3\n" * 10
        warnings = " ".join(load_csv(content, name="x", fs=50).warnings)
        assert "50 Hz is unusually low" in warnings
        assert "Channel flat is constant" in warnings
        assert "Channel gap: 10 samples of 30" in warnings

    def test_ordinary_signal_has_no_warnings(self):
        assert load_csv(timed(360), name="x").warnings == ()

    def test_declared_parts_must_add_up(self):
        header = "# layout: noisy, clean, noise\nx,clean x,noise x"
        good = load_csv(csv_bytes(header, [(3, 1, 2), (5, 4, 1)]), name="x", fs=250)
        assert good.signals.shape == (2, 1)
        assert good.ground_truth.clean.ravel().tolist() == [1, 4]
        assert good.ground_truth.noise.ravel().tolist() == [2, 1]
        with pytest.raises(InvalidSignalError, match="do not add up"):
            load_csv(csv_bytes(header, [(3, 1, 2), (5, 4, 2)]), name="x", fs=250)
        with pytest.raises(DataImportError, match="multiple of three"):
            load_csv(csv_bytes("# layout: noisy, clean, noise\nx,y", [(1, 2), (3, 4)]),
                     name="x", fs=250)


@pytest.fixture
def wfdb_record(tmp_path):
    """A record written with the WFDB package itself: two leads, 360 Hz, 200 units/mV."""
    t = np.arange(3600) / 360
    signal = np.column_stack([np.sin(2 * np.pi * t), 0.5 * np.cos(2 * np.pi * t)])
    wfdb.wrsamp("rec1", fs=360, units=["mV", "mV"], sig_name=["MLII", "V5"], p_signal=signal,
                fmt=["16", "16"], adc_gain=[200, 200], baseline=[0, 0], write_dir=str(tmp_path),
                comments=["65 M"])
    wfdb.wrann("rec1", "atr", np.array([10, 400, 800, 1200]), symbol=["+", "N", "V", "~"],
               write_dir=str(tmp_path))
    return tmp_path, signal


class TestWfdb:
    def test_round_trip(self, wfdb_record):
        directory, signal = wfdb_record
        recording = load_wfdb(directory, "rec1")
        assert recording.fs == 360
        assert recording.channel_names == ("MLII", "V5")
        assert recording.units == ("mV", "mV")
        assert np.max(np.abs(recording.signals - signal)) <= 0.5 / 200 + 1e-12  # half an ADC step
        assert recording.metadata["comments"] == ["65 M"]
        assert recording.origin == "measured"

    def test_only_beat_annotations_count_as_beats(self, wfdb_record):
        recording = load_wfdb(wfdb_record[0], "rec1")
        assert recording.beat_samples().tolist() == [400, 800]  # not the rhythm or noise marks

    def test_invalid_samples_are_nan(self, wfdb_record, tmp_path):
        directory, signal = wfdb_record
        signal = signal.copy()
        signal[5, 0] = np.nan
        wfdb.wrsamp("rec2", fs=360, units=["mV", "mV"], sig_name=["a", "b"], p_signal=signal,
                    fmt=["16", "16"], adc_gain=[200, 200], baseline=[0, 0],
                    write_dir=str(directory))
        assert np.flatnonzero(np.isnan(load_wfdb(directory, "rec2").signals[:, 0])).tolist() == [5]

    def test_uncalibrated_channels_are_not_labelled_as_voltage(self, wfdb_record):
        """The noise records of NSTDB state no gain. WFDB then assumes 200 units per mV."""
        directory, _ = wfdb_record
        header = directory / "rec1.hea"
        lines = header.read_text().splitlines()
        fields = lines[2].split()
        lines[2] = " ".join([*fields[:2], "0", "12", "0", *fields[5:]])
        header.write_text("\n".join(lines) + "\n")
        recording = load_wfdb(directory, "rec1")
        assert recording.units == ("mV", "unknown")
        assert recording.provenance[0]["uncalibrated_channels"] == ["V5"]

    def test_intact_record_has_no_warnings(self, wfdb_record):
        assert load_wfdb(wfdb_record[0], "rec1").warnings == ()

    def test_changed_samples_are_noticed(self, wfdb_record):
        """The header holds the sum of all samples modulo 2^16. One changed bit alters it."""
        path = wfdb_record[0] / "rec1.dat"
        content = bytearray(path.read_bytes())
        content[100] ^= 1  # frame 25, first channel (two channels of two bytes)
        path.write_bytes(bytes(content))
        (warning,) = load_wfdb(wfdb_record[0], "rec1").warnings
        assert "Channel MLII" in warning
        assert "checksum" in warning

    def test_header_without_unit_and_name(self, wfdb_record):
        """WFDB defines mV where a gain has no unit. The assumption is recorded."""
        header = wfdb_record[0] / "rec1.hea"
        lines = header.read_text().splitlines()
        fields = lines[2].split()
        lines[2] = " ".join([*fields[:2], "200", *fields[3:8]])
        header.write_text("\n".join(lines) + "\n")
        recording = load_wfdb(wfdb_record[0], "rec1")
        assert recording.channel_names == ("MLII", "channel_2")
        assert recording.units == ("mV", "mV")
        assert recording.provenance[0]["units_by_format_default"] == ["channel_2"]
        assert "does not name channel 2" in recording.warnings[0]

    @pytest.mark.parametrize("fs", [128.5, 250, 999.75])
    def test_sampling_frequency_is_preserved(self, tmp_path, fs):
        wfdb.wrsamp("r", fs=fs, units=["mV"], sig_name=["a"], fmt=["16"], adc_gain=[200],
                    baseline=[0], p_signal=np.arange(300.0)[:, None] / 200, write_dir=str(tmp_path))
        recording = load_wfdb(tmp_path, "r")
        assert recording.fs == fs
        assert recording.signals.shape == (300, 1)

    def test_empty_signal_file(self, wfdb_record):
        (wfdb_record[0] / "rec1.dat").write_bytes(b"")
        with pytest.raises(DataImportError, match="is empty"):
            load_wfdb(wfdb_record[0], "rec1")

    def test_listing(self, wfdb_record):
        assert list_records(wfdb_record[0]) == ["rec1"]

    def test_missing_files(self, wfdb_record):
        directory, _ = wfdb_record
        with pytest.raises(DataImportError, match="missing"):
            load_wfdb(directory, "absent")
        (directory / "rec1.dat").unlink()
        with pytest.raises(DataImportError, match=r"rec1\.dat"):
            load_wfdb(directory, "rec1")

    @pytest.mark.parametrize("target", ["../secret.dat", "/etc/passwd", "~", ".hidden"])
    def test_header_cannot_reach_other_files(self, wfdb_record, target):
        directory, _ = wfdb_record
        header = directory / "rec1.hea"
        header.write_text(header.read_text().replace("rec1.dat", target))
        with pytest.raises(DataImportError, match="disallowed"):
            load_wfdb(directory, "rec1")

    @pytest.mark.parametrize("name", ["../rec1", "a/b", "", ".."])
    def test_unsafe_record_names(self, wfdb_record, name):
        with pytest.raises(DataImportError):
            load_wfdb(wfdb_record[0], name)

    def test_header_without_sampling_frequency(self, wfdb_record):
        directory, _ = wfdb_record
        header = directory / "rec1.hea"
        lines = header.read_text().splitlines()
        lines[0] = "rec1 2"  # the WFDB format would default to 250 Hz
        header.write_text("\n".join(lines))
        with pytest.raises(DataImportError, match="sampling frequency"):
            load_wfdb(directory, "rec1")

    def test_multi_frequency_records_are_refused_not_averaged(self, tmp_path):
        slow, fast = np.zeros(100), np.arange(400.0) / 400
        wfdb.wrsamp("multi", fs=100, units=["mV", "mV"], sig_name=["a", "b"],
                    e_p_signal=[slow, fast], samps_per_frame=[1, 4], fmt=["16", "16"],
                    adc_gain=[200, 200], baseline=[0, 0], write_dir=str(tmp_path))
        with pytest.raises(DataImportError, match="several samples per frame"):
            load_wfdb(tmp_path, "multi")
