# Tüm modeller buradan import edilir ki Alembic autogenerate ve Base.metadata
# her tabloyu görsün. Yeni model dosyası ekleyince buraya da ekleyin.
from app.models.account import (
    Account,
    AccountAlias,
    AccountMerge,
    Address,
    Contact,
    InstallationPartner,
)
from app.models.ana_panel import AnaPanelDuzeni
from app.models.attachment import Attachment
from app.models.audit import AuditLog
from app.models.bildirim import (
    AracCikisBildirimi,
    AracIhlali,
    AracKullanimKaydi,
    MesaiMuafiyeti,
    ResmiTatil,
    SavunmaSureci,
    WhatsappBildirimi,
)
from app.models.catalog import Product, ProductBundleItem, UrunAlisFiyati, UrunEskiKodu
from app.models.device import Device, DeviceStatusHistory
from app.models.egitim import (
    Competency,
    CompetencyAssessment,
    CourseCompetency,
    PersonnelCertificate,
    ServiceCompetencyRequirement,
    TrainingAttendance,
    TrainingCorrectiveAction,
    TrainingCourse,
    TrainingCriterion,
    TrainingObservation,
    TrainingObservationRating,
    TrainingPlan,
    TrainingSession,
)
from app.models.ekran_duzeni import EkranDuzeni
from app.models.gorev import (
    Board,
    BoardColumn,
    BoardLabel,
    Card,
    CardComment,
    CardLabel,
    CardMember,
)
from app.models.harcirah import (
    HarcirahIlEslesmesi,
    HarcirahIlGrubu,
    HarcirahMasrafi,
    HarcirahTarifesi,
    ServisGorevlendirme,
    ServisGorevlendirmeKisisi,
)
from app.models.ik_belge import IkBelge, IkBelgeOlayi, IkBelgeSablonu, IkGonderim
from app.models.import_batch import ImportBatch
from app.models.irsaliye import BelgeSayaci, Irsaliye, IrsaliyeKalemi
from app.models.izin import IzinOnayi, IzinTalebi
from app.models.login_attempt import LoginAttempt
from app.models.order import Order, OrderLine, OrderReservation
from app.models.ozluk import OzlukBelgesi, OzlukBelgeTuru
from app.models.pdks import PdksAydinlatmaOkumasi, PdksKapisi, PdksKaydi
from app.models.personel import PersonnelNameMap
from app.models.pricing import PriceBatch
from app.models.purchase import (
    GoodsReceipt,
    ImportFile,
    PurchaseOrder,
    PurchaseOrderLine,
)
from app.models.quote import Quote, QuoteLine, QuoteSend, QuoteVersion
from app.models.rbac import (
    BirimSirketi,
    KullaniciSirketi,
    Permission,
    Role,
    RolePermission,
    Sirket,
    UserPermission,
    UserUnit,
)
from app.models.satis_takip import SatisIsBagi
from app.models.service import RmaCase
from app.models.servis_atolye import (
    AtolyeGerekliParca,
    AtolyeModeli,
    WorkshopAccessory,
    WorkshopRecord,
)
from app.models.servis_bakim import (
    MaintenanceContract,
    MaintenanceContractItem,
    MaintenanceExclusionRequest,
    MaintenanceForm,
    MaintenanceFormCheck,
    MaintenanceGenerationRun,
    MaintenanceNonconformity,
    MaintenancePeriod,
    MaintenanceVisit,
)
from app.models.servis_ekipman import ServiceEquipment
from app.models.servis_kiralama import (
    KiralikSatisFaturasi,
    Rental,
    RentalAllocation,
    RentalAsset,
    RentalCatalogItem,
    RentalCheck,
    RentalContact,
    RentalCount,
    RentalCountLine,
    RentalEvent,
    RentalInventoryMovement,
    RentalItem,
)
from app.models.servis_maliyet import ServiceLaborRate, ServiceOrderFinancial
from app.models.servis_parca import (
    ServicePartRequest,
    ServicePartUsageReview,
    ServiceRemovedPart,
    StockCount,
    StockCountLine,
)
from app.models.servis_planlama import (
    ServicePlan,
    ServicePlanMember,
    ServiceUnavailability,
    ServiceVehicle,
    ServiceVisit,
)
from app.models.servis_programlama import ServiceProgramlama
from app.models.servis_yonlendirme import ServisYonlendirme
from app.models.setting import Setting
from app.models.settlement import (
    PartnerSettlement,
    PartnerTariff,
    Payment,
    SettlementDispute,
    SettlementLine,
)
from app.models.sim import SimCard, SimDeviceHistory, SimPlanHistory
from app.models.stock import (
    DepoLokasyonu,
    DeviceCustodyHistory,
    StockMovement,
    Transfer,
    TransferItem,
    Warehouse,
)
from app.models.subscription import (
    Subscription,
    SubscriptionEvent,
    SubscriptionPrice,
)
from app.models.teknik_servis import (
    ServiceAlert,
    ServiceAlertRead,
    ServiceApproval,
    ServiceFaultReason,
    ServiceFrekansBilgisi,
    ServiceHold,
    ServiceHoldReason,
    ServiceMailOutbox,
    ServiceNotificationPref,
    ServiceOrder,
    ServiceOrderAssignment,
    ServiceOrderEvent,
    ServiceOrderSerial,
    ServiceResult,
    ServiceRoleMontaj,
    ServiceSlaPolicy,
    ServiceTimeEntry,
)
from app.models.user import Session, User
from app.models.vehicle import Vehicle
from app.models.workorder import (
    DeviceVehicleAssignment,
    WorkOrder,
    WorkOrderItem,
)
from app.models.zimmet import Zimmet, ZimmetKategorisi, ZimmetTeslimi

__all__ = [
    "RmaCase",
    "PurchaseOrder",
    "PurchaseOrderLine",
    "ImportFile",
    "GoodsReceipt",
    "ImportBatch",
    "BelgeSayaci",
    "Irsaliye",
    "IrsaliyeKalemi",
    "PriceBatch",
    "Subscription",
    "SubscriptionEvent",
    "SubscriptionPrice",
    "Order",
    "OrderLine",
    "OrderReservation",
    "QuoteVersion",
    "QuoteLine",
    "Quote",
    "SatisIsBagi",
    "Warehouse",
    "TransferItem",
    "Transfer",
    "DepoLokasyonu",
    "DeviceCustodyHistory",
    "StockMovement",
    "WorkOrderItem",
    "WorkOrder",
    "SettlementLine",
    "SettlementDispute",
    "Payment",
    "PartnerTariff",
    "PartnerSettlement",
    "DeviceVehicleAssignment",
    "Account",
    "Address",
    "Attachment",
    "AuditLog",
    "Contact",
    "Device",
    "DeviceStatusHistory",
    "InstallationPartner",
    "LoginAttempt",
    "Permission",
    "Product",
    "ProductBundleItem",
    "UrunAlisFiyati",
    "UrunEskiKodu",
    "Board",
    "BoardColumn",
    "BoardLabel",
    "Card",
    "CardComment",
    "CardLabel",
    "CardMember",
    "Role",
    "RolePermission",
    "UserPermission",
    "Session",
    "Setting",
    "SimCard",
    "SimDeviceHistory",
    "SimPlanHistory",
    "User",
    "Vehicle",
    # --- Teknik servis (Dalga 0 + 1) ---
    "AccountAlias",
    "AccountMerge",
    "MaintenanceContract",
    "MaintenanceContractItem",
    "MaintenanceExclusionRequest",
    "MaintenanceForm",
    "MaintenanceFormCheck",
    "MaintenanceGenerationRun",
    "MaintenanceNonconformity",
    "MaintenancePeriod",
    "MaintenanceVisit",
    "PersonnelNameMap",
    "ServiceApproval",
    "ServiceEquipment",
    "ServiceFaultReason",
    "ServiceHold",
    "ServiceHoldReason",
    "ServiceOrder",
    "ServiceOrderAssignment",
    "ServiceOrderEvent",
    "ServiceOrderSerial",
    "ServicePlan",
    "ServicePlanMember",
    "ServiceResult",
    "ServiceRoleMontaj",
    "ServiceFrekansBilgisi",
    "ServiceTimeEntry",
    "ServiceUnavailability",
    "ServiceVehicle",
    "ServiceVisit",
    "UserUnit",
    "BirimSirketi",
    "KullaniciSirketi",
    "Sirket",
    # --- Teknik servis (Dalga 2, D2-S) ---
    "Competency",
    "CompetencyAssessment",
    "PersonnelCertificate",
    "QuoteSend",
    "KiralikSatisFaturasi",
    "Rental",
    "RentalAllocation",
    "RentalAsset",
    "RentalCatalogItem",
    "RentalCheck",
    "RentalContact",
    "RentalEvent",
    "RentalInventoryMovement",
    "RentalItem",
    "ServiceAlert",
    "ServiceAlertRead",
    "ServiceLaborRate",
    "ServiceOrderFinancial",
    "ServiceProgramlama",
    "HarcirahIlEslesmesi",
    "HarcirahIlGrubu",
    "HarcirahMasrafi",
    "HarcirahTarifesi",
    "ServisGorevlendirme",
    "ServisGorevlendirmeKisisi",
    "ServicePartRequest",
    "ServicePartUsageReview",
    "ServiceRemovedPart",
    "ServiceSlaPolicy",
    "StockCount",
    "StockCountLine",
    "TrainingAttendance",
    "TrainingCorrectiveAction",
    "TrainingCourse",
    "TrainingCriterion",
    "TrainingObservation",
    "TrainingObservationRating",
    "TrainingPlan",
    "TrainingSession",
    "AtolyeGerekliParca",
    "AtolyeModeli",
    "WorkshopAccessory",
    "WorkshopRecord",
    # --- Teknik servis (Dalga 3, D3-S) ---
    "CourseCompetency",
    "RentalCount",
    "RentalCountLine",
    "ServiceCompetencyRequirement",
    "ServiceMailOutbox",
    "ServiceNotificationPref",
    # --- İK Bordro ve Belgeler (KARARLAR §11) ---
    "IkBelge",
    "IkBelgeOlayi",
    "IkBelgeSablonu",
    "IkGonderim",
    # --- Ana Panel düzeni (KARARLAR 2026-11-09 S8) ---
    "AnaPanelDuzeni",
    # --- KARARLAR 2026-11-20 ---
    "ServisYonlendirme",
    "IzinTalebi",
    "IzinOnayi",
    # --- Ekran kutucuk düzeni (2026-11-18) ---
    "EkranDuzeni",
    # --- Personel özlük dosyası (2026-11-20) ---
    "OzlukBelgeTuru",
    "OzlukBelgesi",
    # --- Personel zimmeti (2026-12-16) ---
    "Zimmet",
    "ZimmetKategorisi",
    "ZimmetTeslimi",
    # --- PDKS (2026-12-16) ---
    "PdksAydinlatmaOkumasi",
    "PdksKapisi",
    "PdksKaydi",
    # --- Mesai ve araç kuralı bildirimleri (2026-12-28) ---
    "AracCikisBildirimi",
    "AracIhlali",
    "AracKullanimKaydi",
    "MesaiMuafiyeti",
    "ResmiTatil",
    "SavunmaSureci",
    "WhatsappBildirimi",
]
