"""Shared core ORM model exports and client-scoped query enforcement."""

from core.db.models import (
    AICallRecord,
    ApprovalItem,
    AutoApproveRule,
    Base,
    ClientDocumentVault,
    ClientHandle,
    ConnectionRecord,
    CRMDeal,
    DraftRecord,
    EntityRecord,
    FindRecord,
    InboxItemRecord,
    LearningSuggestion,
    LLMRun,
    OpportunityRecord,
    OutcomeRecord,
    PartnerAccount,
    PartnerCommission,
    PipelineRun,
    RunRecord,
    SendRecord,
    ShopVisitLog,
    SourceRecord,
    SuppressionEntry,
    UserAccount,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record

# Canonical Phase 1 domain names mapped to ORM classes
Client = EntityRecord
Account = ClientHandle
Connection = ConnectionRecord
Source = SourceRecord
Find = FindRecord
Opportunity = OpportunityRecord
Draft = DraftRecord
InboxItem = InboxItemRecord
Send = SendRecord
Outcome = OutcomeRecord
Deal = CRMDeal
Commission = PartnerCommission
Run = RunRecord
AICall = AICallRecord
User = UserAccount

__all__ = [
    "AICall",
    "AICallRecord",
    "Account",
    "ApprovalItem",
    "Base",
    "Client",
    "ClientHandle",
    "Commission",
    "Connection",
    "ConnectionRecord",
    "CRMDeal",
    "Deal",
    "Draft",
    "DraftRecord",
    "EntityRecord",
    "Find",
    "FindRecord",
    "InboxItem",
    "InboxItemRecord",
    "LLMRun",
    "Opportunity",
    "OpportunityRecord",
    "Outcome",
    "OutcomeRecord",
    "PartnerAccount",
    "PartnerCommission",
    "PipelineRun",
    "Run",
    "RunRecord",
    "Send",
    "SendRecord",
    "Source",
    "SourceRecord",
    "User",
    "UserAccount",
    "require_client_id",
    "scoped_select",
    "verify_client_record",
]
