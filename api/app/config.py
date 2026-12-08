import os
from dataclasses import dataclass, field

SAFE_ALGORITHMS = frozenset({"RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"})


def _list(name: str, default: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in os.environ.get(name, default).split(",") if x.strip())


@dataclass(frozen=True)
class Settings:
    orion_url: str = os.environ.get("ORION_URL", "http://orion:1026")
    quantumleap_url: str = os.environ.get("QUANTUMLEAP_URL", "http://quantumleap:8668")
    context_url: str = os.environ.get("CONTEXT_URL", "http://context/natal-context.jsonld")
    tenant: str = os.environ.get("NGSILD_TENANT", "")
    timeout: float = float(os.environ.get("ORION_TIMEOUT", "10"))
    orion_connections: int = int(os.environ.get("ORION_MAX_CONNECTIONS", "1"))
    dev_owner: str = os.environ.get("DEV_OWNER", "dev-owner")
    limited_ratio: float = float(os.environ.get("AVAILABILITY_LIMITED_RATIO", "0.7"))
    estimate_turbidity_moderate: float = float(os.environ.get("ESTIMATE_TURBIDITY_MODERATE", "10"))
    estimate_turbidity_high: float = float(os.environ.get("ESTIMATE_TURBIDITY_HIGH", "25"))
    estimate_rain24_moderate: float = float(os.environ.get("ESTIMATE_RAIN24_MODERATE", "10"))
    estimate_rain24_high: float = float(os.environ.get("ESTIMATE_RAIN24_HIGH", "30"))
    estimate_rain72_moderate: float = float(os.environ.get("ESTIMATE_RAIN72_MODERATE", "20"))
    estimate_rain72_high: float = float(os.environ.get("ESTIMATE_RAIN72_HIGH", "50"))
    estimate_rain_coverage: float = float(os.environ.get("ESTIMATE_RAIN_COVERAGE", "0.8"))
    auth_enabled: bool = os.environ.get("AUTH_ENABLED", "true").lower() != "false"
    oidc_issuer: str = os.environ.get("OIDC_ISSUER", "")
    oidc_audience: str = os.environ.get("OIDC_AUDIENCE", "")
    oidc_jwks_url: str = os.environ.get("OIDC_JWKS_URL", "")
    oidc_algorithms: tuple[str, ...] = field(default_factory=lambda: _list("OIDC_ALGORITHMS", "RS256"))
    owner_claim: str = os.environ.get("OWNER_CLAIM", "owner_id")
    clock_skew: int = int(os.environ.get("JWT_CLOCK_SKEW_SECONDS", "30"))
    jwks_cache_seconds: int = int(os.environ.get("JWKS_CACHE_SECONDS", "300"))
    jwks_min_refresh_seconds: int = int(os.environ.get("JWKS_MIN_REFRESH_SECONDS", "30"))
    max_token_bytes: int = int(os.environ.get("MAX_TOKEN_BYTES", "8192"))
    analysis_llm_url: str = os.environ.get("ANALYSIS_LLM_URL", "")
    analysis_llm_key: str = os.environ.get("ANALYSIS_LLM_KEY", "")
    analysis_llm_model: str = os.environ.get("ANALYSIS_LLM_MODEL", "")
    analysis_llm_timeout: float = float(os.environ.get("ANALYSIS_LLM_TIMEOUT", "20"))
    analysis_llm_max_tokens: int = int(os.environ.get("ANALYSIS_LLM_MAX_TOKENS", "800"))
    analysis_max_records: int = int(os.environ.get("ANALYSIS_MAX_RECORDS", "500"))
    analysis_requests_per_minute: int = int(os.environ.get("ANALYSIS_REQUESTS_PER_MINUTE", "30"))
    analysis_provider_calls_per_minute: int = int(os.environ.get("ANALYSIS_PROVIDER_CALLS_PER_MINUTE", "30"))
    analysis_max_inflight: int = int(os.environ.get("ANALYSIS_MAX_INFLIGHT", "2"))
    analysis_water_cadence_minutes: int = int(os.environ.get("ANALYSIS_WATER_CADENCE_MINUTES", "60"))
    analysis_weather_cadence_minutes: int = int(os.environ.get("ANALYSIS_WEATHER_CADENCE_MINUTES", "60"))
    itinerary_llm_max_tokens: int = int(os.environ.get("ITINERARY_LLM_MAX_TOKENS", "1500"))
    itinerary_requests_per_minute: int = int(os.environ.get("ITINERARY_REQUESTS_PER_MINUTE", "20"))
    itinerary_provider_calls_per_minute: int = int(os.environ.get("ITINERARY_PROVIDER_CALLS_PER_MINUTE", "40"))
    itinerary_max_inflight: int = int(os.environ.get("ITINERARY_MAX_INFLIGHT", "2"))
    itinerary_user_messages_per_hour: int = int(os.environ.get("ITINERARY_USER_MESSAGES_PER_HOUR", "20"))

    def problems(self) -> list[str]:
        if self.analysis_max_records < 1 or self.analysis_max_records > 2000:
            return ["ANALYSIS_MAX_RECORDS deve ficar entre 1 e 2000"]
        if not 200 <= self.analysis_llm_max_tokens <= 2000:
            return ["ANALYSIS_LLM_MAX_TOKENS deve ficar entre 200 e 2000"]
        if min(self.analysis_requests_per_minute, self.analysis_provider_calls_per_minute,
               self.analysis_max_inflight) < 1:
            return ["limites de requisições, chamadas ao provedor e concorrência da análise devem ser positivos"]
        if not 300 <= self.itinerary_llm_max_tokens <= 4000:
            return ["ITINERARY_LLM_MAX_TOKENS deve ficar entre 300 e 4000"]
        if min(self.itinerary_requests_per_minute, self.itinerary_provider_calls_per_minute,
               self.itinerary_max_inflight, self.itinerary_user_messages_per_hour) < 1:
            return ["limites do assistente de roteiros devem ser positivos"]
        if min(self.analysis_water_cadence_minutes, self.analysis_weather_cadence_minutes) < 1:
            return ["cadências esperadas das séries históricas devem ser positivas"]
        if self.analysis_llm_url and (not self.analysis_llm_key or not self.analysis_llm_model or not self.analysis_llm_url.startswith("https://")):
            return ["ANALYSIS_LLM_URL exige HTTPS, ANALYSIS_LLM_KEY e ANALYSIS_LLM_MODEL"]
        if self.orion_connections < 1:
            return ["ORION_MAX_CONNECTIONS deve ser 1 ou maior"]
        if not 0 < self.estimate_rain_coverage <= 1:
            return ["ESTIMATE_RAIN_COVERAGE deve estar entre 0 e 1"]
        if not self.auth_enabled:
            return []
        found = [f"{name} não definido" for name, v in (("OIDC_ISSUER", self.oidc_issuer), ("OIDC_AUDIENCE", self.oidc_audience),
                                                         ("OIDC_JWKS_URL", self.oidc_jwks_url)) if not v]
        if not self.oidc_algorithms:
            found.append("OIDC_ALGORITHMS vazio")
        unsafe = [a for a in self.oidc_algorithms if a not in SAFE_ALGORITHMS]
        if unsafe:
            found.append(f"OIDC_ALGORITHMS só aceita algoritmos assimétricos; recusados: {', '.join(unsafe)}")
        if not 0 <= self.clock_skew <= 120:
            found.append("JWT_CLOCK_SKEW_SECONDS deve ficar entre 0 e 120")
        return found


settings = Settings()
