"""Relational schema. See docs/DATABASE.md for the reasoning behind each group."""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index, Integer, String, LargeBinary, Text, UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

SOURCE_LABELS = ("experimental", "literature", "simulated", "prediction")


def now() -> datetime:
    return datetime.now(timezone.utc)


def pk():
    return mapped_column(primary_key=True, default=uuid.uuid4)


def fk(target: str, nullable: bool = True, ondelete: str = "RESTRICT"):
    return mapped_column(ForeignKey(target, ondelete=ondelete), nullable=nullable, index=True)


class Stamped:
    id: Mapped[uuid.UUID] = pk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Scoped(Stamped):
    """A row that belongs to exactly one project."""
    project_id: Mapped[uuid.UUID] = fk("projects.id", nullable=False, ondelete="CASCADE")
    created_by: Mapped[uuid.UUID | None] = fk("users.id", ondelete="SET NULL")


# ---- people and projects ---------------------------------------------------
class Organization(Stamped, Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(200))


class User(Stamped, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(300))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    organization_id: Mapped[uuid.UUID | None] = fk("organizations.id", ondelete="SET NULL")


class Project(Stamped, Base):
    __tablename__ = "projects"
    code: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(300))
    objective: Mapped[str] = mapped_column(Text, default="")
    hypothesis: Mapped[str] = mapped_column(Text, default="")
    background: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(200), default="")
    methodology: Mapped[str] = mapped_column(Text, default="")
    conclusions: Mapped[str] = mapped_column(Text, default="")
    principal_investigator: Mapped[str] = mapped_column(String(200), default="")
    start_date: Mapped[date | None] = mapped_column(Date)
    target_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="active")
    experiment_seq: Mapped[int] = mapped_column(Integer, default=0)
    owner_id: Mapped[uuid.UUID] = fk("users.id", nullable=False)


class ProjectMember(Stamped, Base):
    __tablename__ = "project_members"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_project_members_project_user"),
        CheckConstraint("role in ('owner','editor','viewer')", name="role"),
    )
    project_id: Mapped[uuid.UUID] = fk("projects.id", nullable=False, ondelete="CASCADE")
    user_id: Mapped[uuid.UUID] = fk("users.id", nullable=False, ondelete="CASCADE")
    role: Mapped[str] = mapped_column(String(10), default="viewer")


# ---- materials -------------------------------------------------------------
class Pollutant(Scoped, Base):
    __tablename__ = "pollutants"
    name: Mapped[str] = mapped_column(String(200))
    chemical_form: Mapped[str] = mapped_column(String(200), default="")
    molar_mass_g_mol: Mapped[float | None] = mapped_column(Float)
    notes: Mapped[str] = mapped_column(Text, default="")


class Adsorbent(Scoped, Base):
    __tablename__ = "adsorbents"
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(100), default="")
    biomass: Mapped[str] = mapped_column(String(200), default="")
    pyrolysis_temp_c: Mapped[float | None] = mapped_column(Float)
    activation: Mapped[str] = mapped_column(String(200), default="")
    surface_area_m2_g: Mapped[float | None] = mapped_column(Float)
    pore_volume_cm3_g: Mapped[float | None] = mapped_column(Float)
    material_cost_per_kg: Mapped[float | None] = mapped_column(Float)
    preparation_cost_per_kg: Mapped[float | None] = mapped_column(Float)
    regeneration_efficiency_pct: Mapped[float | None] = mapped_column(Float)
    sustainability_score: Mapped[float | None] = mapped_column(Float)
    property_source: Mapped[str] = mapped_column(String(300), default="")
    notes: Mapped[str] = mapped_column(Text, default="")


class AdsorbentBatch(Scoped, Base):
    __tablename__ = "adsorbent_batches"
    adsorbent_id: Mapped[uuid.UUID] = fk("adsorbents.id", nullable=False)
    label: Mapped[str] = mapped_column(String(100))
    prepared_on: Mapped[date | None] = mapped_column(Date)
    raw_mass_g: Mapped[float | None] = mapped_column(Float)
    product_mass_g: Mapped[float | None] = mapped_column(Float)
    notes: Mapped[str] = mapped_column(Text, default="")


class Sample(Scoped, Base):
    __tablename__ = "samples"
    label: Mapped[str] = mapped_column(String(100))
    batch_id: Mapped[uuid.UUID | None] = fk("adsorbent_batches.id")
    description: Mapped[str] = mapped_column(Text, default="")


# ---- files -----------------------------------------------------------------
class UploadedFile(Scoped, Base):
    __tablename__ = "uploaded_files"
    filename: Mapped[str] = mapped_column(String(300))
    storage_key: Mapped[str] = mapped_column(String(100), unique=True)
    media_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(40), default="attachment")
    annotation: Mapped[str] = mapped_column(Text, default="")


class FileBlob(Base):
    """File contents, used only when STORAGE=database."""
    __tablename__ = "file_blobs"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)


# ---- experiments and raw data ---------------------------------------------
class Experiment(Scoped, Base):
    __tablename__ = "experiments"
    __table_args__ = (UniqueConstraint("project_id", "code", name="uq_experiments_project_code"),)
    code: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(40), default="batch")
    objective: Mapped[str] = mapped_column(Text, default="")
    method: Mapped[str] = mapped_column(Text, default="")
    analytical_technique: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="planned")
    planned_date: Mapped[date | None] = mapped_column(Date)
    replicates: Mapped[int] = mapped_column(Integer, default=3)
    controls: Mapped[str] = mapped_column(Text, default="")
    is_template: Mapped[bool] = mapped_column(Boolean, default=False)
    adsorbent_id: Mapped[uuid.UUID | None] = fk("adsorbents.id")
    prediction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("predictions.id", ondelete="SET NULL", use_alter=True), index=True)
    design: Mapped[dict | None] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer, default=1)
    conditions: Mapped["ExperimentCondition"] = relationship(
        back_populates="experiment", cascade="all, delete-orphan", uselist=False, lazy="joined")


class ExperimentCondition(Base):
    __tablename__ = "experiment_conditions"
    experiment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("experiments.id", ondelete="CASCADE"), primary_key=True)
    pollutant_id: Mapped[uuid.UUID | None] = fk("pollutants.id")
    c0_mg_l: Mapped[float | None] = mapped_column(Float)
    dosage_g_l: Mapped[float | None] = mapped_column(Float)
    volume_ml: Mapped[float | None] = mapped_column(Float)
    ph: Mapped[float | None] = mapped_column(Float)
    contact_time_min: Mapped[float | None] = mapped_column(Float)
    temperature_c: Mapped[float | None] = mapped_column(Float)
    agitation_rpm: Mapped[float | None] = mapped_column(Float)
    particle_size_um: Mapped[str] = mapped_column(String(60), default="")
    pyrolysis_temp_c: Mapped[float | None] = mapped_column(Float)
    electrolyte: Mapped[str] = mapped_column(String(200), default="")
    competing_ions: Mapped[str] = mapped_column(String(300), default="")
    cycle: Mapped[int | None] = mapped_column(Integer)
    experiment: Mapped[Experiment] = relationship(back_populates="conditions")


class ExperimentRevision(Base):
    __tablename__ = "experiment_revisions"
    id: Mapped[uuid.UUID] = pk()
    experiment_id: Mapped[uuid.UUID] = fk("experiments.id", nullable=False, ondelete="CASCADE")
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSONB)
    changed_by: Mapped[uuid.UUID | None] = fk("users.id", ondelete="SET NULL")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class DataImport(Scoped, Base):
    __tablename__ = "data_imports"
    file_id: Mapped[uuid.UUID] = fk("uploaded_files.id", nullable=False)
    experiment_id: Mapped[uuid.UUID] = fk("experiments.id", nullable=False)
    mapping: Mapped[dict] = mapped_column(JSONB)
    summary: Mapped[dict] = mapped_column(JSONB)


class Measurement(Scoped, Base):
    """Raw measurement. Never edited: a correction is a new row that supersedes the old one."""
    __tablename__ = "measurements"
    __table_args__ = (
        CheckConstraint("label in ('experimental','literature','simulated')", name="label"),
        Index("ix_measurements_project_experiment", "project_id", "experiment_id"),
    )
    experiment_id: Mapped[uuid.UUID] = fk("experiments.id", nullable=False)
    sample_id: Mapped[uuid.UUID | None] = fk("samples.id")
    import_id: Mapped[uuid.UUID | None] = fk("data_imports.id")
    source_row: Mapped[int | None] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(20), default="experimental")
    replicate: Mapped[int | None] = mapped_column(Integer)
    time_min: Mapped[float | None] = mapped_column(Float)
    c0_mg_l: Mapped[float | None] = mapped_column(Float)
    ct_mg_l: Mapped[float | None] = mapped_column(Float)
    volume_l: Mapped[float | None] = mapped_column(Float)
    mass_g: Mapped[float | None] = mapped_column(Float)
    ph: Mapped[float | None] = mapped_column(Float)
    temperature_c: Mapped[float | None] = mapped_column(Float)
    is_equilibrium: Mapped[bool] = mapped_column(Boolean, default=False)
    original: Mapped[dict] = mapped_column(JSONB, default=dict)  # values and units exactly as entered
    flags: Mapped[list] = mapped_column(JSONB, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    superseded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("measurements.id"), index=True)
    correction_reason: Mapped[str] = mapped_column(Text, default="")


class CalibrationCurve(Scoped, Base):
    __tablename__ = "calibration_curves"
    name: Mapped[str] = mapped_column(String(200))
    analyte: Mapped[str] = mapped_column(String(200), default="")
    wavelength_nm: Mapped[float | None] = mapped_column(Float)
    points: Mapped[list] = mapped_column(JSONB)
    blanks: Mapped[list] = mapped_column(JSONB, default=list)
    fit: Mapped[dict] = mapped_column(JSONB)


class Calculation(Scoped, Base):
    """Every computed number with what is needed to reproduce it."""
    __tablename__ = "calculations"
    kind: Mapped[str] = mapped_column(String(60), index=True)
    algorithm_version: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300), default="")
    label: Mapped[str] = mapped_column(String(20), default="experimental")
    experiment_id: Mapped[uuid.UUID | None] = fk("experiments.id")
    inputs: Mapped[dict] = mapped_column(JSONB)
    outputs: Mapped[dict] = mapped_column(JSONB)
    assumptions: Mapped[list] = mapped_column(JSONB, default=list)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    dataset_version: Mapped[str] = mapped_column(String(64), default="")
    measurement_ids: Mapped[list] = mapped_column(JSONB, default=list)


# ---- literature ------------------------------------------------------------
class Paper(Scoped, Base):
    __tablename__ = "papers"
    title: Mapped[str] = mapped_column(String(600))
    authors: Mapped[list] = mapped_column(JSONB, default=list)  # [{"family","given"}]
    journal: Mapped[str] = mapped_column(String(300), default="")
    year: Mapped[int | None] = mapped_column(Integer)
    volume: Mapped[str] = mapped_column(String(30), default="")
    issue: Mapped[str] = mapped_column(String(30), default="")
    pages: Mapped[str] = mapped_column(String(40), default="")
    doi: Mapped[str] = mapped_column(String(200), default="")
    abstract: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(100), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    metadata_checked: Mapped[bool] = mapped_column(Boolean, default=False)
    file_id: Mapped[uuid.UUID | None] = fk("uploaded_files.id")


class PaperPage(Base):
    __tablename__ = "paper_pages"
    __table_args__ = (Index("ix_paper_pages_fts", text("to_tsvector('english', text)"), postgresql_using="gin"),)
    id: Mapped[uuid.UUID] = pk()
    paper_id: Mapped[uuid.UUID] = fk("papers.id", nullable=False, ondelete="CASCADE")
    page: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)


class LiteratureValue(Scoped, Base):
    __tablename__ = "literature_values"
    paper_id: Mapped[uuid.UUID] = fk("papers.id", nullable=False, ondelete="CASCADE")
    page: Mapped[int | None] = mapped_column(Integer)
    pollutant: Mapped[str] = mapped_column(String(200), default="")
    adsorbent: Mapped[str] = mapped_column(String(200), default="")
    capacity_mg_g: Mapped[float | None] = mapped_column(Float)
    removal_pct: Mapped[float | None] = mapped_column(Float)
    ph: Mapped[float | None] = mapped_column(Float)
    dosage_g_l: Mapped[float | None] = mapped_column(Float)
    c0_mg_l: Mapped[float | None] = mapped_column(Float)
    contact_time_min: Mapped[float | None] = mapped_column(Float)
    temperature_c: Mapped[float | None] = mapped_column(Float)
    isotherm_model: Mapped[str] = mapped_column(String(60), default="")
    snippet: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="candidate")  # candidate | confirmed


# ---- characterization ------------------------------------------------------
class Characterization(Scoped, Base):
    __tablename__ = "characterizations"
    adsorbent_id: Mapped[uuid.UUID] = fk("adsorbents.id", nullable=False)
    sample_id: Mapped[uuid.UUID | None] = fk("samples.id")
    technique: Mapped[str] = mapped_column(String(40))
    stage: Mapped[str] = mapped_column(String(20), default="before")  # before | after adsorption
    instrument: Mapped[str] = mapped_column(String(200), default="")
    magnification: Mapped[str] = mapped_column(String(40), default="")
    measurement_conditions: Mapped[str] = mapped_column(Text, default="")
    measured_on: Mapped[date | None] = mapped_column(Date)
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(40), default="")
    quantity: Mapped[str] = mapped_column(String(100), default="")
    file_id: Mapped[uuid.UUID | None] = fk("uploaded_files.id")
    interpretation: Mapped[str] = mapped_column(Text, default="")
    interpretation_basis: Mapped[str] = mapped_column(String(300), default="")


# ---- machine learning ------------------------------------------------------
class MLDataset(Scoped, Base):
    __tablename__ = "ml_datasets"
    __table_args__ = (UniqueConstraint("project_id", "name", "version", name="uq_ml_datasets_name_version"),)
    name: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1)
    parent_id: Mapped[uuid.UUID | None] = fk("ml_datasets.id")
    label: Mapped[str] = mapped_column(String(20), default="experimental")
    origin: Mapped[str] = mapped_column(String(300), default="")
    file_id: Mapped[uuid.UUID] = fk("uploaded_files.id", nullable=False)
    n_rows: Mapped[int] = mapped_column(Integer)
    profile: Mapped[dict] = mapped_column(JSONB)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_by: Mapped[uuid.UUID | None] = fk("users.id", ondelete="SET NULL")


class TrainingRun(Scoped, Base):
    __tablename__ = "training_runs"
    dataset_id: Mapped[uuid.UUID] = fk("ml_datasets.id", nullable=False)
    config: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)
    error: Mapped[str] = mapped_column(Text, default="")
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MLModel(Scoped, Base):
    __tablename__ = "ml_models"
    run_id: Mapped[uuid.UUID] = fk("training_runs.id", nullable=False)
    dataset_id: Mapped[uuid.UUID] = fk("ml_datasets.id", nullable=False)
    algorithm: Mapped[str] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer)
    target: Mapped[str] = mapped_column(String(200))
    features: Mapped[list] = mapped_column(JSONB)
    config: Mapped[dict] = mapped_column(JSONB)
    metrics: Mapped[dict] = mapped_column(JSONB)
    diagnostics: Mapped[dict] = mapped_column(JSONB)
    domain: Mapped[dict] = mapped_column(JSONB)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    storage_key: Mapped[str] = mapped_column(String(100))
    sha256: Mapped[str] = mapped_column(String(64))


class Prediction(Scoped, Base):
    __tablename__ = "predictions"
    model_id: Mapped[uuid.UUID] = fk("ml_models.id", nullable=False)
    name: Mapped[str] = mapped_column(String(200), default="")
    inputs: Mapped[dict] = mapped_column(JSONB)
    target: Mapped[str] = mapped_column(String(200))
    value: Mapped[float] = mapped_column(Float)
    lower: Mapped[float | None] = mapped_column(Float)
    upper: Mapped[float | None] = mapped_column(Float)
    derived: Mapped[dict] = mapped_column(JSONB, default=dict)
    contributions: Mapped[list] = mapped_column(JSONB, default=list)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)


class Validation(Scoped, Base):
    __tablename__ = "validation_experiments"
    prediction_id: Mapped[uuid.UUID] = fk("predictions.id", nullable=False)
    experiment_id: Mapped[uuid.UUID] = fk("experiments.id", nullable=False)
    observed: Mapped[float] = mapped_column(Float)
    observed_sd: Mapped[float | None] = mapped_column(Float)
    n: Mapped[int] = mapped_column(Integer)
    absolute_error: Mapped[float] = mapped_column(Float)
    percentage_error: Mapped[float | None] = mapped_column(Float)
    measurement_ids: Mapped[list] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(24), default="unreviewed")
    review_note: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[uuid.UUID | None] = fk("users.id", ondelete="SET NULL")
    added_to_dataset_id: Mapped[uuid.UUID | None] = fk("ml_datasets.id", ondelete="SET NULL")


# ---- notebook, planning, stock --------------------------------------------
class NotebookEntry(Scoped, Base):
    __tablename__ = "notebook_entries"
    entry_date: Mapped[date] = mapped_column(Date)
    category: Mapped[str] = mapped_column(String(40), default="activity")
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    experiment_id: Mapped[uuid.UUID | None] = fk("experiments.id")
    file_id: Mapped[uuid.UUID | None] = fk("uploaded_files.id")
    version: Mapped[int] = mapped_column(Integer, default=1)


class NotebookRevision(Base):
    __tablename__ = "notebook_revisions"
    id: Mapped[uuid.UUID] = pk()
    entry_id: Mapped[uuid.UUID] = fk("notebook_entries.id", nullable=False, ondelete="CASCADE")
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(Text, default="")
    changed_by: Mapped[uuid.UUID | None] = fk("users.id", ondelete="SET NULL")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CalendarItem(Scoped, Base):
    __tablename__ = "calendar_items"
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20), default="task")  # task | milestone | meeting | booking
    due_date: Mapped[date] = mapped_column(Date)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    experiment_id: Mapped[uuid.UUID | None] = fk("experiments.id")
    notes: Mapped[str] = mapped_column(Text, default="")


class InventoryItem(Scoped, Base):
    __tablename__ = "chemical_inventory"
    name: Mapped[str] = mapped_column(String(200))
    cas_number: Mapped[str] = mapped_column(String(20), default="")
    supplier: Mapped[str] = mapped_column(String(200), default="")
    grade: Mapped[str] = mapped_column(String(100), default="")
    lot: Mapped[str] = mapped_column(String(100), default="")
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20))
    reorder_level: Mapped[float | None] = mapped_column(Float)
    location: Mapped[str] = mapped_column(String(200), default="")
    hazards: Mapped[str] = mapped_column(String(300), default="")
    opened_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)


# ---- outputs, assistant, operations ---------------------------------------
class Report(Scoped, Base):
    __tablename__ = "reports"
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    sections: Mapped[list] = mapped_column(JSONB)
    sources: Mapped[list] = mapped_column(JSONB, default=list)
    edited: Mapped[bool] = mapped_column(Boolean, default=False)


class AssistantMessage(Scoped, Base):
    __tablename__ = "assistant_messages"
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(20))  # passages | model
    model: Mapped[str] = mapped_column(String(80), default="")
    sources: Mapped[list] = mapped_column(JSONB, default=list)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)


class Notification(Stamped, Base):
    __tablename__ = "notifications"
    user_id: Mapped[uuid.UUID] = fk("users.id", nullable=False, ondelete="CASCADE")
    project_id: Mapped[uuid.UUID | None] = fk("projects.id", ondelete="CASCADE")
    message: Mapped[str] = mapped_column(String(500))
    href: Mapped[str] = mapped_column(String(200), default="")
    read: Mapped[bool] = mapped_column(Boolean, default=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = pk()
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    user_id: Mapped[uuid.UUID | None] = fk("users.id", ondelete="SET NULL")
    project_id: Mapped[uuid.UUID | None] = fk("projects.id", ondelete="SET NULL")
    action: Mapped[str] = mapped_column(String(40))
    entity: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[str] = mapped_column(String(40), default="")
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
