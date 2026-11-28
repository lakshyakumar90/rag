"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "../../../../components/ui/button";
import { Input } from "../../../../components/ui/input";
import { Badge } from "../../../../components/ui/badge";
import { RowSkeleton } from "../../../../components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../../../components/ui/tabs";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../../../../components/ui/select";
import { DataManagementPanel } from "../../../../components/settings/data-management-panel";
import { EmbeddingProfilesPanel } from "../../../../components/settings/embedding-profiles-panel";
import { ProviderTestRow } from "../../../../components/settings/provider-test-row";
import { api } from "../../../../lib/api/client";
import { useAuth } from "../../../../lib/auth/auth-provider";

const PROVIDER_TYPES = ["openai", "openai-compatible", "anthropic", "ollama"] as const;

export default function SettingsPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [providerType, setProviderType] = useState<(typeof PROVIDER_TYPES)[number]>("openai");
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [defaultProvider, setDefaultProvider] = useState("");
  const [defaultModel, setDefaultModel] = useState("");

  const configs = useQuery({ queryKey: ["provider-configs"], queryFn: api.providerConfigs });
  const cli = useQuery({ queryKey: ["cli-status"], queryFn: api.cliStatus });
  const ai = useQuery({ queryKey: ["ai-providers"], queryFn: api.aiProviders });
  const defaultModels = useQuery({
    queryKey: ["ai-models", defaultProvider],
    queryFn: () => api.aiModels(defaultProvider),
    enabled: Boolean(defaultProvider) && !defaultProvider.startsWith("config:"),
    staleTime: 300_000,
    retry: 1,
  });

  useEffect(() => {
    const saved = ai.data?.defaults;
    if (saved) {
      setDefaultProvider(saved.provider);
      setDefaultModel(saved.model ?? "");
    }
  }, [ai.data?.defaults]);

  const saveDefaults = useMutation({
    mutationFn: () => api.saveAIDefaults(defaultProvider, defaultModel.trim() || null),
    onSuccess: () => {
      toast.success("Default provider and model saved");
      void queryClient.invalidateQueries({ queryKey: ["ai-providers"] });
    },
    onError: () => toast.error("Could not save the defaults"),
  });

  const saveProfile = useMutation({
    mutationFn: () => api.updateMe(fullName || null),
    onSuccess: () => {
      toast.success("Profile saved");
      queryClient.invalidateQueries({ queryKey: ["me"] });
    },
    onError: () => toast.error("Could not save the profile"),
  });
  const addConfig = useMutation({
    mutationFn: () =>
      api.addProviderConfig({
        provider_type: providerType,
        base_url: baseUrl || null,
        model: model || null,
        api_key: apiKey,
      }),
    onSuccess: () => {
      setApiKey("");
      toast.success("Provider saved");
      queryClient.invalidateQueries({ queryKey: ["provider-configs"] });
    },
    onError: () => toast.error("Could not save the provider"),
  });
  const deleteConfig = useMutation({
    mutationFn: (id: string) => api.deleteProviderConfig(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["provider-configs"] }),
  });

  return (
    <Tabs defaultValue="profile">
      <TabsList className="mb-6">
        <TabsTrigger value="profile">Profile</TabsTrigger>
        <TabsTrigger value="providers">AI providers</TabsTrigger>
        <TabsTrigger value="cli">Local CLI</TabsTrigger>
        <TabsTrigger value="embeddings">Embeddings</TabsTrigger>
        <TabsTrigger value="data">Data</TabsTrigger>
      </TabsList>

      <TabsContent value="profile">
        <section className="max-w-xl">
          <h2 className="text-[14px] font-semibold">Your profile</h2>
          <p className="mt-1 text-[12px] text-muted-foreground">{user?.email}</p>
          <form
            className="mt-5 flex flex-col gap-2 sm:flex-row"
            onSubmit={(event) => {
              event.preventDefault();
              saveProfile.mutate();
            }}
          >
            <Input
              aria-label="Full name"
              placeholder="Full name"
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
            />
            <Button type="submit">Save</Button>
          </form>
        </section>
      </TabsContent>

      <TabsContent value="providers">
        <section className="max-w-3xl">
          <h2 className="text-[14px] font-semibold">Defaults for new chats</h2>
          <p className="mt-1 text-[12px] text-muted-foreground">
            New conversations start with these settings. You can still override them
            inside the Chat composer.
          </p>
          {ai.isLoading ? <RowSkeleton lines={1} /> : null}
          <div className="mt-4 flex flex-col gap-2 sm:flex-row">
            <Select value={defaultProvider} onValueChange={setDefaultProvider}>
              <SelectTrigger aria-label="Default provider" className="sm:w-56">
                <SelectValue placeholder="Provider" />
              </SelectTrigger>
              <SelectContent>
                {(ai.data?.options ?? []).map((option) => (
                  <SelectItem key={option.id} value={option.id}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Input
              aria-label="Default model"
              list="default-model-options"
              placeholder="Model (optional)"
              value={defaultModel}
              maxLength={160}
              onChange={(event) => setDefaultModel(event.target.value)}
            />
            <datalist id="default-model-options">
              {[
                ...new Set(
                  [
                    ai.data?.options.find((option) => option.id === defaultProvider)
                      ?.default_model,
                    ...(defaultModels.data?.models ?? []),
                  ].filter((id): id is string => Boolean(id)),
                ),
              ].map((id) => (
                <option key={id} value={id} />
              ))}
            </datalist>
            <Button
              disabled={!defaultProvider || saveDefaults.isPending}
              onClick={() => saveDefaults.mutate()}
            >
              Save defaults
            </Button>
          </div>

          <div className="mt-10 border-t border-border pt-6">
            <h2 className="text-[14px] font-semibold">Test a connection</h2>
            <p className="mt-1 text-[12px] text-muted-foreground">
              Each test sends a one-token request with the selected model. Keys are
              never returned to the browser or written to logs.
            </p>
            <div className="mt-4 border-t border-border">
              {(ai.data?.options ?? []).map((option) => (
                <ProviderTestRow key={option.id} option={option} />
              ))}
              {!ai.isLoading && !ai.data?.options.length ? (
                <p className="py-8 text-[13px] text-muted-foreground">
                  No providers available.
                </p>
              ) : null}
            </div>
          </div>

          <div className="mt-10 border-t border-border pt-6">
            <div className="flex items-center gap-2">
              <KeyRound size={15} className="text-muted-foreground" />
              <h2 className="text-[14px] font-semibold">Bring your own key</h2>
            </div>
            <p className="mt-1 text-[12px] text-muted-foreground">
              Keys are encrypted at rest and never shown again after saving.
            </p>
            <form
              className="mt-5 flex flex-col gap-2 lg:flex-row"
              onSubmit={(event) => {
                event.preventDefault();
                addConfig.mutate();
              }}
            >
              <Select
                value={providerType}
                onValueChange={(value) =>
                  setProviderType(value as (typeof PROVIDER_TYPES)[number])
                }
              >
                <SelectTrigger aria-label="Provider type" className="lg:w-48">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {PROVIDER_TYPES.map((type) => (
                    <SelectItem key={type} value={type}>
                      {type}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Input
                aria-label="Base URL"
                placeholder="Base URL (optional)"
                value={baseUrl}
                onChange={(event) => setBaseUrl(event.target.value)}
              />
              <Input
                aria-label="Model"
                placeholder="Model (optional)"
                value={model}
                onChange={(event) => setModel(event.target.value)}
              />
              <Input
                aria-label="API key"
                type="password"
                placeholder="API key"
                value={apiKey}
                onChange={(event) => setApiKey(event.target.value)}
                required
              />
              <Button type="submit">Add</Button>
            </form>
            <div className="mt-6">
              {configs.data?.map((config) => (
                <div
                  key={config.id}
                  className="flex flex-wrap items-center gap-3 border-b border-border px-2 py-3 text-[12px]"
                >
                  <span className="font-medium">{config.provider_type}</span>
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {config.model ?? "default"} · ••••{config.key_last4}
                  </span>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Delete ${config.provider_type} key`}
                    className="ml-auto"
                    onClick={() => deleteConfig.mutate(config.id)}
                  >
                    <Trash2 size={14} className="text-destructive" />
                  </Button>
                </div>
              ))}
            </div>
          </div>
        </section>
      </TabsContent>

      <TabsContent value="cli">
        <section className="max-w-xl">
          <h2 className="text-[14px] font-semibold">Local CLI providers</h2>
          <p className="mt-1 text-[12px] leading-relaxed text-muted-foreground">
            Off by default. Enable with{" "}
            <code className="font-mono">ENABLE_CLI_PROVIDERS=true</code> and run
            the backend on the host — the CLI binaries and logins are not
            available in Docker.
          </p>
          {cli.isLoading ? <RowSkeleton lines={1} /> : null}
          {cli.data ? (
            <div className="mt-5 flex flex-wrap items-center gap-2">
              <Badge tone="neutral">
                {cli.data.enabled ? "enabled" : "disabled"}
              </Badge>
              {cli.data.in_container ? (
                <Badge tone="neutral">in container</Badge>
              ) : null}
            </div>
          ) : null}
          <div className="mt-4 border-t border-border">
            {Object.entries(cli.data?.tools ?? {}).map(([name, status]) => (
              <div
                key={name}
                className="flex items-center gap-3 border-b border-border px-2 py-3 text-[12px]"
              >
                <span className="font-mono">{name}</span>
                <span className="ml-auto text-muted-foreground">
                  {status.installed
                    ? status.logged_in
                      ? "installed · logged in"
                      : "installed · not logged in"
                    : "not installed"}
                </span>
              </div>
            ))}
          </div>
        </section>
      </TabsContent>

      <TabsContent value="embeddings">
        <EmbeddingProfilesPanel workspaceId={workspaceId} />
      </TabsContent>

      <TabsContent value="data">
        <DataManagementPanel workspaceId={workspaceId} />
      </TabsContent>
    </Tabs>
  );
}
