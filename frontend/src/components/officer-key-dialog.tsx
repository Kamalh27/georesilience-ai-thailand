"use client";

import { KeyRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { setOfficerKeyAsker } from "@/lib/officer";

/** Asks for the officer key when the server refuses a write (see lib/officer.ts). */
export function OfficerKeyDialog() {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const resolver = useRef<((k: string | null) => void) | null>(null);

  useEffect(() => {
    setOfficerKeyAsker(
      () =>
        new Promise((resolve) => {
          resolver.current?.(null);
          resolver.current = resolve;
          setValue("");
          setOpen(true);
        }),
    );
    return () => setOfficerKeyAsker(null);
  }, []);

  const finish = (key: string | null) => {
    resolver.current?.(key);
    resolver.current = null;
    setOpen(false);
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && finish(null)}>
      <DialogContent className="sm:max-w-md">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            finish(value.trim() || null);
          }}
          className="grid gap-4"
        >
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <KeyRound className="size-4" /> Officer key needed
            </DialogTitle>
            <DialogDescription>
              Changes on this server (monitoring areas, alerts, report review) are limited to
              officers. The key is kept for this browser tab only.
            </DialogDescription>
          </DialogHeader>
          <Input
            type="password"
            autoFocus
            autoComplete="current-password"
            placeholder="Officer key"
            value={value}
            onChange={(e) => setValue(e.target.value)}
          />
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => finish(null)}>
              Cancel
            </Button>
            <Button type="submit" disabled={!value.trim()}>
              Continue
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
