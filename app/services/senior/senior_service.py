import httpx
from typing import List, Dict, Any, Optional
from app.core.exceptions import AppException, ErrorCode
from app.core.config import settings # Import settings for EXTERNAL_COMPANY_API_BASE_URL
# from app.utils.db_client import tenant_client_context_by_company_id # No longer needed for external API calls
import json # For profile serialization

class SeniorService:

    @staticmethod
    async def create_senior(company_id: str, name: str, profile: Dict[str, Any]) -> Dict[str, Any]:
        external_api_base_url = settings.EXTERNAL_COMPANY_API_BASE_URL.rstrip('/')
        url = f"{external_api_base_url}/api/Senior/AddSenior"

        async with httpx.AsyncClient() as client:
            try:
                payload = {
                    "company_id": company_id,
                    "name": name,
                    "profile": json.dumps(profile) # Ensure profile is sent as a JSON string if API expects it
                }
                response = await client.post(url, json=payload)
                response.raise_for_status()
                
                data = response.json()
                if data.get("status") == "success" and data.get("senior") is not None:
                    senior_data = data["senior"]
                    return {
                        "id": senior_data.get("senpai_id"),
                        "name": senior_data.get("senpai_name"),
                        "profile": json.loads(senior_data.get("profile", "{}")), # Deserialize profile back to dict
                    }
                else:
                    logger.error(f"External API returned unexpected data for create_senior: {data}")
                    raise AppException(
                        ErrorCode.INTERNAL_SERVER_ERROR,
                        "Failed to create senior via external API due to unexpected response."
                    )
            except httpx.HTTPStatusError as e:
                logger.error(f"HTTP error calling external API for create_senior: {e.response.status_code} - {e.response.text}", exc_info=True)
                raise AppException(
                    ErrorCode.SERVICE_UNAVAILABLE,
                    f"Failed to create senior via external API: HTTP {e.response.status_code}",
                    context={"error_details": e.response.text}
                )
            except Exception as e:
                logger.error(f"Unexpected error calling external API for create_senior: {e}", exc_info=True)
                raise AppException(
                    ErrorCode.INTERNAL_SERVER_ERROR,
                    f"Failed to create senior via external API: {str(e)}"
                )

    @staticmethod
    async def get_senior_profile(senior_identifier: str, company_id: str) -> Optional[Dict[str, Any]]:
        # Fetch all seniors from the external API and filter by ID or name
        seniors = await SeniorService.list_seniors(company_id)
        
        for senior in seniors:
            if senior.get("id") == senior_identifier or senior.get("name", "").lower() == senior_identifier.lower():
                return senior
        return None

    @staticmethod
    async def list_seniors(company_id: str) -> List[Dict[str, Any]]:
        external_api_base_url = settings.EXTERNAL_COMPANY_API_BASE_URL.rstrip('/')
        url = f"{external_api_base_url}/api/v1/company/{company_id}/senpai"
        
        # Import logger inside method to avoid circular imports if any, or use the global one if available
        from app.core.logging import get_logger
        logger = get_logger(__name__)

        logger.info(f"Fetching seniors from: {url}")

        async with httpx.AsyncClient() as client:
            try:
                response = await client.get(url)
                logger.info(f"External API Response Status: {response.status_code}")
                response.raise_for_status()  # Raise an exception for 4xx/5xx responses
                
                data = response.json()
                logger.info(f"External API Response Data: {data}")

                if data.get("status") == "success" and data.get("senpais") is not None:
                    # 外部APIのレスポンス形式に合わせてキーを調整
                    formatted_seniors = []
                    for s in data["senpais"]:
                        formatted_seniors.append({
                            "id": s.get("senpai_id"),
                            "name": s.get("senpai_name"),
                            "profile": json.loads(s.get("profile", "{}")) if isinstance(s.get("profile"), str) else s.get("profile", {}),
                            "created_at": s.get("created_at")
                        })
                    logger.info(f"Formatted seniors: {formatted_seniors}")
                    return formatted_seniors
                else:
                    logger.error(f"External API returned unexpected data for list_seniors: {data}")
                    raise AppException(
                        ErrorCode.INTERNAL_SERVER_ERROR,
                        "Failed to retrieve senior list from external API due to unexpected response."
                    )
            except httpx.HTTPStatusError as e:
                logger.error(f"HTTP error calling external API for list_seniors: {e.response.status_code} - {e.response.text}", exc_info=True)
                raise AppException(
                    ErrorCode.SERVICE_UNAVAILABLE,
                    f"Failed to retrieve senior list from external API: HTTP {e.response.status_code}",
                    context={"error_details": e.response.text}
                )
            except Exception as e:
                logger.error(f"Unexpected error calling external API for list_seniors: {e}", exc_info=True)
                raise AppException(
                    ErrorCode.INTERNAL_SERVER_ERROR,
                    f"Failed to retrieve senior list from external API: {str(e)}"
                )

    @staticmethod
    async def update_senior(senior_id: str, company_id: str, name: Optional[str] = None, profile: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        external_api_base_url = settings.EXTERNAL_COMPANY_API_BASE_URL.rstrip('/')
        url = f"{external_api_base_url}/api/Senior/UpdateSenior"

        async with httpx.AsyncClient() as client:
            try:
                payload = {
                    "id": senior_id,
                    "company_id": company_id,
                    "name": name,
                    "profile": json.dumps(profile) if profile is not None else None
                }
                response = await client.put(url, json=payload)
                response.raise_for_status()

                data = response.json()
                if data.get("status") == "success" and data.get("senior") is not None:
                    senior_data = data["senior"]
                    return {
                        "id": senior_data.get("senpai_id"),
                        "name": senior_data.get("senpai_name"),
                        "profile": json.loads(senior_data.get("profile", "{}")) if isinstance(senior_data.get("profile"), str) else senior_data.get("profile", {}),
                    }
                else:
                    logger.error(f"External API returned unexpected data for update_senior: {data}")
                    raise AppException(
                        ErrorCode.INTERNAL_SERVER_ERROR,
                        "Failed to update senior via external API due to unexpected response."
                    )
            except httpx.HTTPStatusError as e:
                logger.error(f"HTTP error calling external API for update_senior: {e.response.status_code} - {e.response.text}", exc_info=True)
                raise AppException(
                    ErrorCode.SERVICE_UNAVAILABLE,
                    f"Failed to update senior via external API: HTTP {e.response.status_code}",
                    context={"error_details": e.response.text}
                )
            except Exception as e:
                logger.error(f"Unexpected error calling external API for update_senior: {e}", exc_info=True)
                raise AppException(
                    ErrorCode.INTERNAL_SERVER_ERROR,
                    f"Failed to update senior via external API: {str(e)}"
                )

    @staticmethod
    async def delete_senior(senior_id: str, company_id: str) -> bool:
        external_api_base_url = settings.EXTERNAL_COMPANY_API_BASE_URL.rstrip('/')
        url = f"{external_api_base_url}/api/Senior/DeleteSenior/{senior_id}"

        async with httpx.AsyncClient() as client:
            try:
                # Assuming company_id might be needed as a query parameter or header for deletion
                # For simplicity, sending as query parameter if API requires it.
                response = await client.delete(url, params={"company_id": company_id})
                response.raise_for_status()
                
                data = response.json()
                if data.get("status") == "success":
                    return True
                else:
                    logger.error(f"External API returned unexpected data for delete_senior: {data}")
                    raise AppException(
                        ErrorCode.INTERNAL_SERVER_ERROR,
                        "Failed to delete senior via external API due to unexpected response."
                    )
            except httpx.HTTPStatusError as e:
                logger.error(f"HTTP error calling external API for delete_senior: {e.response.status_code} - {e.response.text}", exc_info=True)
                raise AppException(
                    ErrorCode.SERVICE_UNAVAILABLE,
                    f"Failed to delete senior via external API: HTTP {e.response.status_code}",
                    context={"error_details": e.response.text}
                )
            except Exception as e:
                logger.error(f"Unexpected error calling external API for delete_senior: {e}", exc_info=True)
                raise AppException(
                    ErrorCode.INTERNAL_SERVER_ERROR,
                    f"Failed to delete senior via external API: {str(e)}"
                )
