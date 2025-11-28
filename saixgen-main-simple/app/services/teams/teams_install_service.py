import httpx
from datetime import datetime, timezone
from app.core.exceptions import AppException, ErrorCode
from app.core.logging import get_logger
from app.db.master_prisma.prisma import Prisma
from typing import Dict, Any
# from app.services.azure.key_vault import KeyVaultClient

logger = get_logger(__name__)

class TeamsInstallService:

    @staticmethod
    async def handle_installation_update(activity: Dict[str, Any], client: httpx.AsyncClient):
        """
        Botのインストール/アンインストールイベントを処理する
        """
        action = activity.get("action")
        conversation = activity.get("conversation", {})
        teams_tenant_id = conversation.get("tenantId")
        service_url = activity.get("serviceUrl")

        if not teams_tenant_id:
            raise AppException(ErrorCode.BAD_REQUEST, "Teams tenant ID not found in activity.")

        if action == "add":
            await TeamsInstallService.add_workspace(teams_tenant_id, service_url, activity, client)
        elif action == "remove":
            await TeamsInstallService.remove_workspace(teams_tenant_id)
        else:
            logger.warning(f"Unhandled installation action: {action}")

    @staticmethod
    async def add_workspace(teams_tenant_id: str, service_url: str, activity: Dict[str, Any], client: httpx.AsyncClient):
        """
        Teamsワークスペース情報をデータベースに仮登録し、設定を促すメッセージを送信する
        """
        logger.info(f"Provisionally adding new Teams workspace for tenant: {teams_tenant_id}")

        async with Prisma() as db:
            # 既存のワークスペースがないか確認
            workspace = await db.teamsworkspace.find_unique(
                where={"teamsTenantId": teams_tenant_id}
            )
            if not workspace:
                # 仮登録
                await db.teamsworkspace.create(
                    data={
                        "teamsTenantId": teams_tenant_id,
                        "serviceUrl": service_url,
                        "installedAt": datetime.now(timezone.utc),
                        # tenantIdはまだ不明
                    }
                )
                logger.info(f"Provisional workspace created for tenant: {teams_tenant_id}")
            else:
                # サービスURLが変更されている可能性があるので更新
                await db.teamsworkspace.update(
                    where={"teamsTenantId": teams_tenant_id},
                    data={"serviceUrl": service_url}
                )
                logger.info(f"Workspace for tenant {teams_tenant_id} already exists. Updated service URL.")

        # Botからウェルカムメッセージとcompany_id設定を促すアダプティブカードを送信する
        from app.services.teams.teams_service import TeamsService
        await TeamsService.send_welcome_message(activity, client)
        logger.info("Welcome message sending process initiated.")



    @staticmethod
    async def complete_installation(teams_tenant_id: str, company_id: str):
        """
        提供されたcompany_idを使って、Teamsワークスペースの登録を完了する
        """
        logger.info(f"Completing installation for tenant '{teams_tenant_id}' with company_id '{company_id}'")

        if not company_id:
            raise AppException(ErrorCode.BAD_REQUEST, "Company ID is required.")

        async with Prisma() as db:
            # company_idから対応するTenantsレコードを検索
            tenant = await db.tenants.find_first(where={"companyId": company_id})
            if not tenant:
                raise AppException(ErrorCode.NOT_FOUND, f"Company with ID '{company_id}' not found.")

            # 仮登録されたワークスペースを更新
            updated_workspaces = await db.teamsworkspace.update_many(
                where={"teamsTenantId": teams_tenant_id},
                data={"tenantId": tenant.id}
            )

            if updated_workspaces == 0:
                raise AppException(ErrorCode.NOT_FOUND, f"Provisional workspace for tenant '{teams_tenant_id}' not found.")

            logger.info(f"Successfully linked workspace for tenant '{teams_tenant_id}' to company '{company_id}'")

    @staticmethod
    async def remove_workspace(teams_tenant_id: str):
        """
        Teamsワークスペース情報をデータベースから削除する
        """
        logger.info(f"Removing Teams workspace for tenant: {teams_tenant_id}")
        async with Prisma() as db:
            await db.teamsworkspace.delete_many(
                where={"teamsTenantId": teams_tenant_id}
            )
            logger.info(f"Successfully removed Teams workspace for tenant: {teams_tenant_id}")

            # TODO: Key Vaultから関連するシークレットを削除する処理 (オプション)
