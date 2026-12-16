from pydantic import SecretStr
from pydantic_settings import BaseSettings
from sqlalchemy import URL


class Settings(BaseSettings):
    db_host: str = "postgres"
    db_port: int = 5432
    db_name: str = "enlace_rural"

    # Usuario limitado con el que se conecta la aplicación.
    db_app_user: str = "enlace_app"
    db_app_password: SecretStr

    # Dueño de las tablas: solo para migraciones. La API no debe recibirlo.
    db_owner_user: str | None = None
    db_owner_password: SecretStr | None = None

    # Firma de las sesiones. Solo la necesita el servicio de la API.
    jwt_secret: SecretStr | None = None
    cors_origins: list[str] = ["http://localhost:5173"]

    def _url(self, usuario: str, password: SecretStr) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=usuario,
            password=password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )

    @property
    def app_url(self) -> URL:
        return self._url(self.db_app_user, self.db_app_password)

    @property
    def owner_url(self) -> URL:
        if not self.db_owner_user or not self.db_owner_password:
            raise RuntimeError("Las migraciones requieren DB_OWNER_USER y DB_OWNER_PASSWORD")
        return self._url(self.db_owner_user, self.db_owner_password)
