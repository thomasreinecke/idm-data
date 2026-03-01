# src/models.py
from sqlalchemy import Column, Integer, BigInteger, String, DateTime, Boolean, Date
from sqlalchemy.orm import declarative_base

Base = declarative_base()

class SyncState(Base):
    """Dedicated tracker to ensure syncs resume exactly where they left off without relying on data MAX()"""
    __tablename__ = 'sync_state'
    table_name = Column(String, primary_key=True)
    last_ts = Column(DateTime, nullable=False)
    last_pk = Column(BigInteger, nullable=False)

class ContactMaster(Base):
    __tablename__ = 'contact_master_v3_dimension_current'

    contact_master_key = Column(Integer, primary_key=True, autoincrement=False)
    universal_record_number_individual = Column(String)
    universal_record_number_company = Column(String)
    company_master_key = Column(Integer)
    location_company_id = Column(String)
    location_company_key = Column(Integer)
    client_status_type_key = Column(Integer)
    iso_country_key = Column(Integer)
    contact_tier = Column(String)
    contact_tier_date = Column(DateTime)
    individual_name_prefix = Column(String)
    individual_name_first = Column(String)
    individual_name_middle = Column(String)
    individual_name_last = Column(String)
    individual_name_suffix = Column(String)
    indiv_prf_name = Column(String)
    alternate_name = Column(String)
    indiv_prf_name_alt = Column(String)
    katakana_name = Column(String)
    katakana_individual_name_first = Column(String)
    katakana_individual_name_last = Column(String)
    alternate_individual_name_prefix = Column(String)
    alternate_individual_name_first = Column(String)
    alternate_individual_name_middle = Column(String)
    alternate_individual_name_last = Column(String)
    alternate_individual_name_suffix = Column(String)
    job_title = Column(String)
    job_title_alt = Column(String)
    honorary_title = Column(String)
    job_role_key = Column(Integer)
    preferred_language = Column(String)
    email_address = Column(String)
    business_partner_flag = Column(String)
    student_flag = Column(String)
    usfederal_flag = Column(String)
    ibmer_flag = Column(String)
    uspublic_flag = Column(String)
    individual_address_media_id = Column(BigInteger)
    primary_address_line_1 = Column(String)
    primary_address_line_2 = Column(String)
    primary_address_line_3 = Column(String)
    city_name = Column(String)
    state_name = Column(String)
    postal_code = Column(String)
    prmry_county_name = Column(String)
    primary_address_country = Column(String)
    primary_address_country_key = Column(Integer)
    primary_address_preference = Column(String)
    target_persona = Column(String)
    area_of_responsibility = Column(String)
    dq_individual_name_cleansing_code = Column(BigInteger)
    dq_individual_name_cleansing_override_code = Column(BigInteger)
    dq_individual_name_flag = Column(Integer)
    dq_job_title_cleansing_code = Column(BigInteger)
    dq_job_title_cleansing_override_code = Column(BigInteger)
    dq_job_title_flag = Column(Integer)
    create_timestamp = Column(DateTime)
    update_timestamp = Column(DateTime, index=True)
    source_modified_timestamp = Column(DateTime)
    first_created_by_application_name = Column(String)
    last_updated_application_name = Column(String)
    dq_primary_address_cleansing_type_code = Column(BigInteger)
    dq_primary_address_cleansing_override_type_code = Column(BigInteger)
    dq_primary_address_flag = Column(Integer)
    contact_dq_flag = Column(Integer)
    map_to_urn = Column(Integer)
    email_hash_bucket = Column(Integer)
    content_hash = Column(String)
    revision = Column(Integer)
    deleted = Column(Boolean)
    placeholder = Column(Boolean)
    placeholder_source_object = Column(String)
    placeholder_source_system = Column(String)
    effective_date = Column(Date)
    audit_timestamp = Column(DateTime, index=True)

class JobRole(Base):
    __tablename__ = 'external_contact_job_role_dimension_current'
    surrogate_key = Column(Integer, primary_key=True, autoincrement=False)
    code = Column(String)
    name = Column(String)
    persona = Column(String)
    persona_code = Column(String)

class Geography(Base):
    __tablename__ = 'geography_v3_dimension_current'
    surrogate_key = Column(Integer, primary_key=True, autoincrement=False)
    code = Column(String)
    name = Column(String)

class ClientStatus(Base):
    __tablename__ = 'client_status_type_dimension_current'
    client_status_type_key = Column(Integer, primary_key=True, autoincrement=False)
    client_status_type_name = Column(String)

class ContactMethod(Base):
    __tablename__ = 'contact_method_v3_dimension_current'
    contact_method_key = Column(Integer, primary_key=True, autoincrement=False)
    contact_master_key = Column(Integer, index=True)
    contact_method = Column(String)
    contact_method_type_description = Column(String)
    audit_timestamp = Column(DateTime, index=True)

class ContactPrivacyPreference(Base):
    __tablename__ = 'contact_privacy_preference_v3_dimension_current'
    privacy_preference_key = Column(Integer, primary_key=True, autoincrement=False)
    contact_method_key = Column(Integer, index=True)
    preference_value = Column(String)
    granular_preference_type_code = Column(String)
    audit_timestamp = Column(DateTime, index=True)

class LocationCompany(Base):
    __tablename__ = 'location_company_v2_dimension'
    sk_location_company_business_view = Column(Integer, primary_key=True, autoincrement=False)
    location_company_code = Column(String, index=True)
    sk_total_addressable_market_indicator = Column(Integer, index=True)
    audit_timestamp = Column(DateTime, index=True)