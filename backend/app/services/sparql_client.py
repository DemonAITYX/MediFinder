from typing import Any

import httpx
from rdflib import Graph

from app.core.config import Settings, get_settings


class FusekiError(Exception):
    """Base exception untuk error komunikasi dengan Apache Jena Fuseki."""


class FusekiConnectionError(FusekiError):
    """Muncul saat server Apache Jena Fuseki tidak aktif atau tidak dapat dijangkau."""


class FusekiQueryError(FusekiError):
    """Muncul saat Fuseki mengembalikan error HTTP atau hasil query tidak valid."""


class SparqlClient:
    """Async SPARQL 1.1 client menggunakan httpx.AsyncClient untuk Apache Jena Fuseki."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _get_auth(self) -> httpx.BasicAuth | None:
        if self.settings.fuseki_user and self.settings.fuseki_password:
            return httpx.BasicAuth(
                self.settings.fuseki_user,
                self.settings.fuseki_password,
            )
        return None

    async def check_health(self) -> tuple[bool, str]:
        """Mengecek apakah server Apache Jena Fuseki aktif dan merespons."""
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.fuseki_timeout,
                auth=self._get_auth(),
            ) as client:
                response = await client.get(self.settings.fuseki_ping_endpoint)
                if response.status_code == 200:
                    return True, "connected"
                return False, f"unexpected status code: {response.status_code}"
        except httpx.ConnectError:
            return False, "Fuseki server tidak aktif atau tidak dapat dijangkau"
        except httpx.TimeoutException:
            return False, "Koneksi ke server Fuseki timeout"
        except httpx.HTTPError as exc:
            return False, f"HTTP error saat menghubungi Fuseki: {exc}"

    async def select(self, query: str) -> list[dict[str, str]]:
        """Menjalankan query SPARQL SELECT dan mengembalikan list binding sederhana."""
        headers = {
            "Accept": "application/sparql-results+json",
            "Content-Type": "application/sparql-query; charset=utf-8",
        }
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.fuseki_timeout,
                auth=self._get_auth(),
            ) as client:
                response = await client.post(
                    self.settings.fuseki_query_endpoint,
                    content=query.encode("utf-8"),
                    headers=headers,
                )
                response.raise_for_status()
                payload: dict[str, Any] = response.json()
        except httpx.ConnectError as exc:
            raise FusekiConnectionError(
                "Tidak dapat terhubung ke server Apache Jena Fuseki. Pastikan layanan Fuseki sudah berjalan."
            ) from exc
        except httpx.TimeoutException as exc:
            raise FusekiConnectionError(
                "Koneksi ke Apache Jena Fuseki melebihi batas waktu (timeout)."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise FusekiQueryError(
                f"Fuseki menolak query SELECT (HTTP {exc.response.status_code}): {exc.response.text}"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise FusekiQueryError(f"Gagal memproses respons SELECT dari Fuseki: {exc}") from exc

        bindings = payload.get("results", {}).get("bindings", [])
        rows: list[dict[str, str]] = []
        for binding in bindings:
            row = {key: val.get("value", "") for key, val in binding.items()}
            rows.append(row)
        return rows

    async def ask(self, query: str) -> bool:
        """Menjalankan query SPARQL ASK dan mengembalikan nilai boolean (Open World Assumption)."""
        headers = {
            "Accept": "application/sparql-results+json",
            "Content-Type": "application/sparql-query; charset=utf-8",
        }
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.fuseki_timeout,
                auth=self._get_auth(),
            ) as client:
                response = await client.post(
                    self.settings.fuseki_query_endpoint,
                    content=query.encode("utf-8"),
                    headers=headers,
                )
                response.raise_for_status()
                payload: dict[str, Any] = response.json()
        except httpx.ConnectError as exc:
            raise FusekiConnectionError(
                "Tidak dapat terhubung ke server Apache Jena Fuseki. Pastikan layanan Fuseki sudah berjalan."
            ) from exc
        except httpx.TimeoutException as exc:
            raise FusekiConnectionError(
                "Koneksi ke Apache Jena Fuseki melebihi batas waktu (timeout)."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise FusekiQueryError(
                f"Fuseki menolak query ASK (HTTP {exc.response.status_code}): {exc.response.text}"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise FusekiQueryError(f"Gagal memproses respons ASK dari Fuseki: {exc}") from exc

        return bool(payload.get("boolean", False))

    async def construct(
        self,
        query: str,
        accept: str = "text/turtle",
    ) -> Graph:
        """Menjalankan query SPARQL CONSTRUCT dan mengembalikan rdflib.Graph."""
        headers = {
            "Accept": accept,
            "Content-Type": "application/sparql-query; charset=utf-8",
        }
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.fuseki_timeout,
                auth=self._get_auth(),
            ) as client:
                response = await client.post(
                    self.settings.fuseki_query_endpoint,
                    content=query.encode("utf-8"),
                    headers=headers,
                )
                response.raise_for_status()
                raw_rdf = response.text
        except httpx.ConnectError as exc:
            raise FusekiConnectionError(
                "Tidak dapat terhubung ke server Apache Jena Fuseki. Pastikan layanan Fuseki sudah berjalan."
            ) from exc
        except httpx.TimeoutException as exc:
            raise FusekiConnectionError(
                "Koneksi ke Apache Jena Fuseki melebihi batas waktu (timeout)."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise FusekiQueryError(
                f"Fuseki menolak query CONSTRUCT (HTTP {exc.response.status_code}): {exc.response.text}"
            ) from exc
        except httpx.HTTPError as exc:
            raise FusekiQueryError(f"Gagal memproses respons CONSTRUCT dari Fuseki: {exc}") from exc

        rdf_format = "json-ld" if "ld+json" in accept else "turtle"
        graph = Graph()
        try:
            graph.parse(data=raw_rdf, format=rdf_format)
        except Exception as exc:
            raise FusekiQueryError(f"Gagal mem-parsing graf RDF dari Fuseki: {exc}") from exc
        return graph


sparql_client = SparqlClient()
