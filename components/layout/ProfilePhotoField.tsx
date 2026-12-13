"use client";

import { Avatar } from "@/components/ui/Avatar";
import { Button } from "@/components/ui/Button";
import { updateAvatar } from "@/lib/api/auth";
import { useAction } from "@/lib/hooks/useApi";
import { useMounted } from "@/lib/hooks/useMounted";
import { checkImageFile, IMAGE_ACCEPT, imageFileToSquareDataUrl } from "@/lib/image";
import { useAuthStore } from "@/lib/stores/auth";
import { cn } from "@/lib/utils";
import { Camera, Trash2 } from "lucide-react";
import { useRef } from "react";

/**
 * The signed-in account's profile picture with Upload / Change and Remove.
 * Used on every role's profile page; saving updates the header avatar at once.
 */
export function ProfilePhotoField({
  fallback,
  className,
  avatarClassName,
  children,
}: {
  /** Shown in the circle when the account has no name yet (e.g. "R" for rider). */
  fallback?: React.ReactNode;
  className?: string;
  avatarClassName?: string;
  /** Name, email and badges shown beside the photo. */
  children?: React.ReactNode;
}) {
  const mounted = useMounted();
  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const setSession = useAuthStore((s) => s.setSession);
  const input = useRef<HTMLInputElement>(null);
  const action = useAction();
  const photo = mounted ? user?.avatarUrl : undefined;

  async function save(image: string | null, success: string) {
    const next = await action.run(image ? "upload" : "remove", () => updateAvatar(image), success);
    if (next && token && user) setSession({ ...user, ...next, avatarUrl: next.avatarUrl }, token);
  }

  async function pick(file: File | undefined) {
    if (input.current) input.current.value = "";
    if (!file) return;
    const problem = checkImageFile(file);
    if (problem) {
      action.setMessage("");
      action.setError(problem);
      return;
    }
    let dataUrl: string;
    try {
      dataUrl = await imageFileToSquareDataUrl(file);
    } catch (err) {
      action.setError(err instanceof Error ? err.message : "This file could not be read as an image.");
      return;
    }
    await save(dataUrl, "Profile picture updated.");
  }

  const busy = action.busy !== "";
  return (
    <div className={className}>
      <div className="flex flex-wrap items-center gap-4">
        <div className="relative shrink-0">
          <Avatar
            src={photo}
            name={mounted ? user?.name : ""}
            fallback={fallback}
            className={cn("h-16 w-16 text-lg ring-2 ring-surface", avatarClassName, busy && "opacity-60")}
          />
          <button
            type="button"
            onClick={() => input.current?.click()}
            disabled={busy}
            aria-label={photo ? "Change profile picture" : "Upload a profile picture"}
            className="absolute -bottom-1 -right-1 grid h-7 w-7 place-items-center rounded-full border border-border bg-surface text-muted shadow-sm transition-colors hover:border-border-strong hover:text-text disabled:opacity-50"
          >
            <Camera className="h-3.5 w-3.5" />
          </button>
        </div>
        <div className="min-w-0 flex-1">{children}</div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button size="sm" variant="soft" type="button" onClick={() => input.current?.click()} disabled={busy}>
          <Camera className="h-4 w-4" />
          {action.busy === "upload" ? "Uploading…" : photo ? "Change photo" : "Upload photo"}
        </Button>
        {photo && (
          <Button size="sm" variant="ghost" type="button" onClick={() => void save(null, "Profile picture removed.")} disabled={busy}>
            <Trash2 className="h-4 w-4" />
            {action.busy === "remove" ? "Removing…" : "Remove"}
          </Button>
        )}
        <span className="text-xs text-muted">JPG, PNG or WebP, up to 5 MB. We crop it to a square.</span>
        <input ref={input} type="file" accept={IMAGE_ACCEPT} className="sr-only" tabIndex={-1} aria-hidden onChange={(e) => void pick(e.target.files?.[0])} />
      </div>
      {action.message && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{action.message}</p>}
      {action.error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{action.error}</p>}
    </div>
  );
}
