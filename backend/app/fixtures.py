from datetime import date, datetime, timezone

from backend.app.models import (
    Citation,
    DocumentCategory,
    DocumentMetadata,
    RegulatoryStatus,
)


FIXTURE_TIMESTAMP = datetime(2026, 1, 1, tzinfo=timezone.utc)

SEEDED_DOCUMENTS = [
    DocumentMetadata(
        id="demo-retail-lending-2-1",
        title="Demo Retail Lending Policy",
        filename="demo_retail_lending_policy_v2_1.pdf",
        media_type="application/pdf",
        size_bytes=248_320,
        uploaded_at=FIXTURE_TIMESTAMP,
        updated_at=FIXTURE_TIMESTAMP,
        source="seeded_fixture",
        status="available_mock",
        category=DocumentCategory.POLICY,
        issuer="Demo Retail Banking Division",
        version="2.1",
        effective_date=date(2026, 1, 15),
        regulatory_status=RegulatoryStatus.EFFECTIVE,
        tags=["retail lending", "credit approval"],
        notes="Synthetic fixture for interface demonstration only.",
        fictional=True,
        has_file=False,
    ),
    DocumentMetadata(
        id="demo-data-handling-3-0",
        title="Demo Customer Data Handling Standard",
        filename="demo_customer_data_handling_v3_0.pdf",
        media_type="application/pdf",
        size_bytes=184_112,
        uploaded_at=FIXTURE_TIMESTAMP,
        updated_at=FIXTURE_TIMESTAMP,
        source="seeded_fixture",
        status="available_mock",
        category=DocumentCategory.POLICY,
        issuer="Demo Data Governance Office",
        version="3.0",
        effective_date=date(2026, 3, 1),
        regulatory_status=RegulatoryStatus.EFFECTIVE,
        tags=["customer data", "retention"],
        notes="Synthetic fixture for interface demonstration only.",
        fictional=True,
        has_file=False,
    ),
    DocumentMetadata(
        id="demo-aml-monitoring-1-4",
        title="Demo AML Alert Monitoring Procedure",
        filename="demo_aml_alert_monitoring_v1_4.docx",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        size_bytes=96_404,
        uploaded_at=FIXTURE_TIMESTAMP,
        updated_at=FIXTURE_TIMESTAMP,
        source="seeded_fixture",
        status="available_mock",
        category=DocumentCategory.PROCEDURE,
        issuer="Demo Financial Crime Operations",
        version="1.4",
        effective_date=date(2025, 11, 10),
        regulatory_status=RegulatoryStatus.EFFECTIVE,
        tags=["AML", "alerts"],
        notes="Synthetic fixture for interface demonstration only.",
        fictional=True,
        has_file=False,
    ),
    DocumentMetadata(
        id="demo-risk-classification-2-0",
        title="Demo Risk Classification Circular",
        filename="demo_risk_classification_circular_v2_0.pdf",
        media_type="application/pdf",
        size_bytes=315_880,
        uploaded_at=FIXTURE_TIMESTAMP,
        updated_at=FIXTURE_TIMESTAMP,
        source="seeded_fixture",
        status="available_mock",
        category=DocumentCategory.CIRCULAR,
        issuer="Demo Risk Office",
        version="2.0",
        effective_date=date(2026, 2, 20),
        regulatory_status=RegulatoryStatus.EFFECTIVE,
        tags=["risk classification"],
        notes="Synthetic fixture for interface demonstration only.",
        fictional=True,
        has_file=False,
    ),
]


CITATIONS = {
    "lending": Citation(
        document_id="demo-retail-lending-2-1",
        title="Demo Retail Lending Policy",
        version="2.1",
        effective_date=date(2026, 1, 15),
        clause="7.3",
        page=18,
        excerpt=(
            "Applications above the delegated approval threshold require review by "
            "the Retail Credit Committee before disbursement."
        ),
    ),
    "risk": Citation(
        document_id="demo-risk-classification-2-0",
        title="Demo Risk Classification Circular",
        version="2.0",
        effective_date=date(2026, 2, 20),
        clause="4.2(b)",
        page=11,
        excerpt=(
            "The revised classification test replaces only the quantitative criteria "
            "in clause 4.2; the qualitative indicators remain effective."
        ),
    ),
    "data": Citation(
        document_id="demo-data-handling-3-0",
        title="Demo Customer Data Handling Standard",
        version="3.0",
        effective_date=date(2026, 3, 1),
        clause="5.1",
        page=14,
        excerpt=(
            "Customer records must be retained only for the approved business or "
            "regulatory period and access must be logged."
        ),
    ),
    "aml": Citation(
        document_id="demo-aml-monitoring-1-4",
        title="Demo AML Alert Monitoring Procedure",
        version="1.4",
        effective_date=date(2025, 11, 10),
        clause="6.4",
        page=22,
        excerpt=(
            "High-risk alerts require documented analyst review and escalation to the "
            "AML duty manager within the defined review window."
        ),
    ),
}
