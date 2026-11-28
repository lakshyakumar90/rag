"use client";

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2, Loader2, XCircle } from "lucide-react";
import { Button } from "../ui/button";
import { Input } from "../ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";
import { api, type AIProviderOption } from "../../lib/api/client";

export function ProviderTestRow({ option }: { option: AIProviderOption }) {
  const [model, setModel] = useState(option.default_model ?? "");
  const [manual, setManual] = useState(false);
  const models = useQuery({
    queryKey: ["ai-models", option.id],
    queryFn: () => api.aiModels(option.id, option.config_id ?? undefined),
    enabled: option.discovery && option.available,
    staleTime: 300_000,
    retry: 1,
  });
  const test = useMutation({
    mutationFn: () =>
      api.testAIProvider(option.id, model.trim() || null, option.config_id ?? null),
  });

  const discovered = [
    ...new Set(
      [option.default_model, ...(models.data?.models ?? []), model].filter(
        (id): id is string => Boolean(id),
      ),
    ),
  ];
  const showSelect = !manual && discovered.length > 0;

  return (
    <div className="grid gap-x-3 gap-y-1.5 border-b border-border px-2 py-3 text-[12px] sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-center">
      <div className="min-w-0">
        <p className="truncate font-medium">{option.label}</p>
        <p className="text-[10px] text-muted-foreground">
          {option.available ? "available" : "not installed on this host"}
        </p>
      </div>
      <div className="flex min-w-0 items-center gap-2">
        {showSelect ? (
          <Select
            value={model || "__default"}
            disabled={!option.available}
            onValueChange={(value) => {
              if (value === "__manual") {
                setManual(true);
              } else {
                setModel(value === "__default" ? "" : value);
              }
            }}
          >
            <SelectTrigger aria-label={`Model for ${option.label}`} className="w-full min-w-0">
              <SelectValue placeholder="Choose model" />
            </SelectTrigger>
            <SelectContent className="max-h-72 max-w-[min(24rem,85vw)]">
              <SelectItem value="__default">
                {option.default_model ? `${option.default_model} (default)` : "Default model"}
              </SelectItem>
              {discovered.map((id) => (
                <SelectItem key={id} value={id}>
                  {id}
                </SelectItem>
              ))}
              {option.manual_model ? (
                <SelectItem value="__manual">Enter model ID…</SelectItem>
              ) : null}
            </SelectContent>
          </Select>
        ) : (
          <Input
            aria-label={`Model for ${option.label}`}
            placeholder={option.manual_model ? "Model ID (type or choose)" : "Model"}
            value={model}
            maxLength={160}
            onChange={(event) => setModel(event.target.value)}
          />
        )}
      </div>
      <div className="flex items-center justify-start sm:justify-end">
        <Button
          variant="outline"
          size="sm"
          className="shrink-0 whitespace-nowrap"
          disabled={!option.available || test.isPending}
          onClick={() => test.mutate()}
        >
          {test.isPending ? <Loader2 size={13} className="animate-spin" /> : null}
          {test.isPending ? "Testing…" : "Test connection"}
        </Button>
      </div>
      {test.isSuccess && test.data.ok ? (
        <div
          role="status"
          className="flex items-center gap-1 text-[11px] text-muted-foreground sm:col-span-3 sm:justify-end"
        >
          <CheckCircle2 size={12} className="shrink-0" />
          <span>{test.data.detail}</span>
        </div>
      ) : null}
      {test.isError || (test.isSuccess && !test.data.ok) ? (
        <div
          role="alert"
          className="flex items-center gap-1 text-[11px] text-foreground sm:col-span-3 sm:justify-end"
        >
          <XCircle size={12} className="shrink-0" />
          <span>
            {test.isSuccess
              ? test.data.detail
              : test.error instanceof Error
                ? test.error.message
                : "Connection test failed"}
          </span>
        </div>
      ) : null}
    </div>
  );
}
