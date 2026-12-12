from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    PROJECT_NAME: str = "EduTrack — School Attendance Management System"
    API_V1_PREFIX: str = "/api"
    DATABASE_URL: str = "sqlite:///./attendance.db"
    SECRET_KEY: str = "dev-secret-key-change-in-production-9f8e7d6c5b4a"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 12
    LOW_ATTENDANCE_THRESHOLD: float = 75.0
    CORS_ORIGINS: str = "*"
    CORS_ORIGIN_REGEX: str | None = None

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
