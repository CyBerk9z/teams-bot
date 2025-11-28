-- CreateTable
CREATE TABLE "tenants" (
    "id" UUID NOT NULL,
    "company_name" VARCHAR(225) NOT NULL,
    "company_id" UUID NOT NULL,
    "company_server_name" VARCHAR(225) NOT NULL,
    "allowed_domains" VARCHAR(255)[] DEFAULT ARRAY[]::VARCHAR(255)[],
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL,

    CONSTRAINT "tenants_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "invitation_tokens" (
    "id" UUID NOT NULL,
    "token" VARCHAR(64)[],
    "company_id" UUID NOT NULL,
    "issued_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "expires_at" TIMESTAMPTZ NOT NULL,
    "used" BOOLEAN NOT NULL DEFAULT false,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL,

    CONSTRAINT "invitation_tokens_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "slack_workspaces" (
    "id" UUID NOT NULL,
    "tenant_id" UUID NOT NULL,
    "team_id" VARCHAR(255) NOT NULL,
    "bot_user_id" VARCHAR(255) NOT NULL,
    "scopes" VARCHAR(255)[],
    "installed_at" TIMESTAMPTZ NOT NULL,
    "last_sync_at" TIMESTAMPTZ,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL,

    CONSTRAINT "slack_workspaces_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "slack_install_states" (
    "id" UUID NOT NULL,
    "company_id" UUID NOT NULL,
    "state" VARCHAR(255) NOT NULL,
    "expires_at" TIMESTAMPTZ NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "slack_install_states_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "teams_workspaces" (
    "id" UUID NOT NULL,
    "tenant_id" UUID,
    "teams_tenant_id" VARCHAR(255) NOT NULL,
    "service_url" VARCHAR(255) NOT NULL,
    "installed_at" TIMESTAMPTZ NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMPTZ NOT NULL,

    CONSTRAINT "teams_workspaces_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "teams_install_states" (
    "id" UUID NOT NULL,
    "company_id" UUID NOT NULL,
    "state" VARCHAR(255) NOT NULL,
    "expires_at" TIMESTAMPTZ NOT NULL,
    "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "teams_install_states_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "tenants_company_id_key" ON "tenants"("company_id");

-- CreateIndex
CREATE UNIQUE INDEX "tenants_company_server_name_key" ON "tenants"("company_server_name");

-- CreateIndex
CREATE UNIQUE INDEX "invitation_tokens_company_id_key" ON "invitation_tokens"("company_id");

-- CreateIndex
CREATE UNIQUE INDEX "slack_workspaces_team_id_key" ON "slack_workspaces"("team_id");

-- CreateIndex
CREATE UNIQUE INDEX "slack_install_states_company_id_state_key" ON "slack_install_states"("company_id", "state");

-- CreateIndex
CREATE UNIQUE INDEX "teams_workspaces_teams_tenant_id_key" ON "teams_workspaces"("teams_tenant_id");

-- CreateIndex
CREATE UNIQUE INDEX "teams_install_states_company_id_state_key" ON "teams_install_states"("company_id", "state");

-- AddForeignKey
ALTER TABLE "invitation_tokens" ADD CONSTRAINT "invitation_tokens_company_id_fkey" FOREIGN KEY ("company_id") REFERENCES "tenants"("company_id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "slack_workspaces" ADD CONSTRAINT "slack_workspaces_tenant_id_fkey" FOREIGN KEY ("tenant_id") REFERENCES "tenants"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "teams_workspaces" ADD CONSTRAINT "teams_workspaces_tenant_id_fkey" FOREIGN KEY ("tenant_id") REFERENCES "tenants"("id") ON DELETE SET NULL ON UPDATE CASCADE;
