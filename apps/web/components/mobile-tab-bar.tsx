"use client";

import Link from "next/link";
import type { LucideIcon } from "lucide-react";
import { MoreHorizontal } from "lucide-react";
import { cn } from "../lib/utils";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "./ui/dropdown-menu";

export type TabItem = {
  href: string;
  label: string;
  icon: LucideIcon;
  active?: boolean;
};

/** One bottom navigation, shared by the workspace shell and the dashboard. */
export function MobileTabBar({ items, more }: { items: TabItem[]; more: TabItem[] }) {
  const moreActive = more.some((item) => item.active);
  return (
    <nav className="fixed inset-x-0 bottom-0 z-30 grid h-16 grid-cols-5 items-stretch border-t border-border bg-surface/95 backdrop-blur-xl lg:hidden">
      {items.map((item) => (
        <Link
          key={item.href + item.label}
          href={item.href}
          className={cn(
            "flex flex-col items-center justify-center gap-1 px-1 text-center text-[10px] leading-tight",
            item.active ? "font-medium text-accent" : "text-muted-foreground",
          )}
        >
          <item.icon size={18} strokeWidth={item.active ? 2.1 : 1.7} />
          {item.label}
        </Link>
      ))}
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button
            type="button"
            aria-label="More pages"
            className={cn(
              "flex flex-col items-center justify-center gap-1 text-[10px]",
              moreActive ? "font-medium text-accent" : "text-muted-foreground",
            )}
          >
            <MoreHorizontal size={18} />
            More
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent side="top" align="end" className="w-48">
          {more.map((item) => (
            <DropdownMenuItem key={item.href + item.label} asChild>
              <Link href={item.href}>
                <item.icon size={15} /> {item.label}
              </Link>
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
    </nav>
  );
}
