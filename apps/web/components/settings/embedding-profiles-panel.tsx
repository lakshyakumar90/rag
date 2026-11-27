"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Input } from "../ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";
import { api } from "../../lib/api/client";

export function EmbeddingProfilesPanel({ workspaceId }: { workspaceId: string }) {
  const queryClient = useQueryClient();
  const profiles = useQuery({
    queryKey: ["embedding-profiles"],
    queryFn: api.embeddingProfiles,
  });
  const [name, setName] = useState("");
  const [provider, setProvider] = useState("ollama");
  const [model, setModel] = useState("");
  const [dimension, setDimension] = useState("768");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ["embedding-profiles"] });

  const create = useMutation({
    mutationFn: () =>
      api.createEmbeddingProfile({
        name: name.trim(),
        provider,
        model: model.trim(),
        dimension: Number(dimension),
        distance: "Cosine",
        version: 1,
        base_url: baseUrl.trim() || undefined,
        api_key: apiKey || undefined,
      }),
    onSuccess: () => {
      setApiKey("");
      toast.success("Profile created — validate it before switching");
      invalidate();
    },
    onError: () => toast.error("Could not create the profile"),
  });
  const validate = useMutation({
    mutationFn: (profileName: string) =>
      api.validateEmbeddingProfile(profileName),
    onSuccess: (result) => {
      toast[result.ok ? "success" : "error"](result.detail);
      invalidate();
    },
  });
  const switchProfile = useMutation({
    mutationFn: (profileName: string) =>
      api.switchWorkspaceProfile(workspaceId, profileName),
    onSuccess: () => toast.success("Replacement index is being built"),
    onError: () => toast.error("Could not start the profile switch"),
  });

  return (
    <section className="max-w-3xl">
      <h2 className="text-[14px] font-semibold">Embedding profiles</h2>
      <p className="mt-1 text-[12px] text-muted-foreground">
        Incompatible profiles use separate vector collections. A workspace switch
        builds the replacement index first, then flips once it is ready.
      </p>
      <div className="mt-4 border-t border-border">
        {(profiles.data ?? []).map((profile) => (
          <div
            key={profile.id}
            className="flex flex-wrap items-center gap-2 border-b border-border px-2 py-3 text-[12px]"
          >
            <span className="font-medium">{profile.name}</span>
            <span className="font-mono text-[10px] text-muted-foreground">
              {profile.provider} · {profile.model} · {profile.dimension}d
            </span>
            <Badge tone={profile.enabled ? "accent" : "neutral"}>
              {profile.enabled ? "validated" : "unvalidated"}
            </Badge>
            <div className="ml-auto flex gap-1">
              {!profile.enabled ? (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => validate.mutate(profile.name)}
                >
                  Validate
                </Button>
              ) : (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => switchProfile.mutate(profile.name)}
                >
                  Use in this workspace
                </Button>
              )}
            </div>
          </div>
        ))}
      </div>
      <form
        className="mt-6 grid gap-2 sm:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault();
          create.mutate();
        }}
      >
        <Input
          aria-label="Profile name"
          placeholder="multilingual-v2"
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
        />
        <Input
          aria-label="Embedding model"
          placeholder="Model ID"
          value={model}
          onChange={(e) => setModel(e.target.value)}
          required
        />
        <Select value={provider} onValueChange={setProvider}>
          <SelectTrigger aria-label="Embedding provider">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="ollama">Ollama</SelectItem>
            <SelectItem value="openai-compatible">OpenAI-compatible</SelectItem>
          </SelectContent>
        </Select>
        <Input
          aria-label="Dimension"
          type="number"
          min={1}
          value={dimension}
          onChange={(e) => setDimension(e.target.value)}
          required
        />
        <Input
          aria-label="Embedding base URL"
          placeholder="Base URL (optional)"
          value={baseUrl}
          onChange={(e) => setBaseUrl(e.target.value)}
        />
        <Input
          aria-label="Embedding API key"
          type="password"
          placeholder="API key (optional)"
          value={apiKey}
          onChange={(e) => setApiKey(e.target.value)}
        />
        <Button type="submit" disabled={create.isPending}>
          Add profile
        </Button>
      </form>
    </section>
  );
}
