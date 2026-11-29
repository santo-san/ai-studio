"""Jenis error pipeline untuk menentukan apakah job layak diulang otomatis."""


class NonRetryable(RuntimeError):
    """Kegagalan karena isi/konfigurasi (mis. naskah tidak lolos review, QC gagal): mengulang tidak membantu."""
