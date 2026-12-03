"""Haberleşme kiralaması: Kontrol edildi + iki onaylı kapanış (2026-12-03 sahip kararı)

Kullanıcı isteği: Haberleşme kiralaması altı aşamayla yürüsün (Yeni kayıt →
Hazırlanıyor → Teslim edildi → İade alındı → Kontrol edildi → Kapandı); her
kapanış önce Haberleşme takım liderinin (onaya gönderenin yöneticisi,
`users.yonetici_id` — yeni rol AÇILMAZ), sonra teknik servis yöneticisinin
onayına gitsin.

YALNIZ EKLEME + kısıt genişletme:
- `rentals.status`: KONTROL_EDILDI, ONAY_BEKLIYOR (`ck_rental_durum` yeniden).
- `rental_events.tur`: ONAY_ISTEK, ONAY, RED (`ck_revent_tur` yeniden).
- `rentals.kapanis_lider_id` (FK users, SET NULL), `rentals.kapanis_lider_onay_at`.
- İzin `kiralama.kapanis_onay` → SERVIS_YONETICI (özelleştirilmiş rol dahil;
  özelleştirilmemiş roller açılışta `sync_roles` ile de eşitlenir).

Mevcut kayıtlar değişmez. BEDEL / GERİ ALMA: downgrade onay bekleyen ve
kontrol edilmiş kiralamaları DEPOYA_ALINDI'ya, yeni olay satırlarını NOT'a
çevirir; atanan lider ve onay anı kaybolur.

Revision ID: fcv000000001
Revises: fcu000000001
Create Date: 2026-12-03

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "fcv000000001"
down_revision: str | None = "fcu000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DURUM_ESKI = (
    "TALEP",
    "PLANLANDI",
    "HAZIRLANIYOR",
    "SEVK_EDILDI",
    "KURULUM_YAPILDI",
    "DEVREYE_ALINDI",
    "TOPLANDI",
    "DEPOYA_ALINDI",
    "KAPANDI",
    "IPTAL",
)
_DURUM_YENI = (*_DURUM_ESKI[:8], "KONTROL_EDILDI", "ONAY_BEKLIYOR", *_DURUM_ESKI[8:])
_OLAY_ESKI = (
    "OLUSTUR",
    "DURUM",
    "ASAMA",
    "TAHSIS",
    "SEVK",
    "IADE",
    "KONTROL",
    "IPTAL",
    "DUZELTME",
    "TARIH",
    "SORUMLU",
    "KALEM",
    "IRTIBAT",
    "NOT",
)
_OLAY_YENI = (*_OLAY_ESKI, "ONAY_ISTEK", "ONAY", "RED")
_IZIN = "kiralama.kapanis_onay"


def _in(sutun: str, degerler: tuple[str, ...]) -> str:
    return f"{sutun} IN (" + ", ".join(f"'{d}'" for d in degerler) + ")"


def upgrade() -> None:
    op.drop_constraint("ck_rental_durum", "rentals", type_="check")
    op.create_check_constraint("ck_rental_durum", "rentals", _in("status", _DURUM_YENI))
    op.drop_constraint("ck_revent_tur", "rental_events", type_="check")
    op.create_check_constraint("ck_revent_tur", "rental_events", _in("tur", _OLAY_YENI))
    op.add_column("rentals", sa.Column("kapanis_lider_id", sa.BigInteger(), nullable=True))
    op.add_column(
        "rentals", sa.Column("kapanis_lider_onay_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_foreign_key(
        "fk_rentals_kapanis_lider_id_users",
        "rentals",
        "users",
        ["kapanis_lider_id"],
        ["id"],
        ondelete="SET NULL",
    )
    baglanti = op.get_bind()
    baglanti.execute(
        sa.text(
            "INSERT INTO permissions (code, module, description) VALUES (:k, :m, :a) "
            "ON CONFLICT (code) DO NOTHING"
        ),
        {
            "k": _IZIN,
            "m": "Kiralama",
            "a": "Haberleşme kiralamasının kapanışını teknik servis yöneticisi olarak onaylar",
        },
    )
    baglanti.execute(
        sa.text(
            "INSERT INTO role_permissions (role_id, permission_code) "
            "SELECT id, :k FROM roles WHERE code = 'SERVIS_YONETICI' ON CONFLICT DO NOTHING"
        ),
        {"k": _IZIN},
    )


def downgrade() -> None:
    baglanti = op.get_bind()
    baglanti.execute(
        sa.text(
            "UPDATE rentals SET status = 'DEPOYA_ALINDI' "
            "WHERE status IN ('KONTROL_EDILDI', 'ONAY_BEKLIYOR')"
        )
    )
    baglanti.execute(
        sa.text("UPDATE rental_events SET tur = 'NOT' WHERE tur IN ('ONAY_ISTEK', 'ONAY', 'RED')")
    )
    baglanti.execute(
        sa.text("DELETE FROM role_permissions WHERE permission_code = :k"), {"k": _IZIN}
    )
    baglanti.execute(sa.text("DELETE FROM permissions WHERE code = :k"), {"k": _IZIN})
    op.drop_constraint("fk_rentals_kapanis_lider_id_users", "rentals", type_="foreignkey")
    op.drop_column("rentals", "kapanis_lider_onay_at")
    op.drop_column("rentals", "kapanis_lider_id")
    op.drop_constraint("ck_revent_tur", "rental_events", type_="check")
    op.create_check_constraint("ck_revent_tur", "rental_events", _in("tur", _OLAY_ESKI))
    op.drop_constraint("ck_rental_durum", "rentals", type_="check")
    op.create_check_constraint("ck_rental_durum", "rentals", _in("status", _DURUM_ESKI))
