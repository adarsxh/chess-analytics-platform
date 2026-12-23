"use client";

/**
 * Board sounds, made in the browser with the Web Audio API (no audio files): a soft click
 * for a move, a heavier one for a capture, two quick tones for check. Mute is remembered.
 */
import { useSyncExternalStore } from "react";

import type { Sound } from "@/lib/uci";

const MUTE_KEY = "chess:sound-muted";
const listeners = new Set<() => void>();
let context: AudioContext | null = null;

export function playSound(kind: Sound): void {
  if (typeof window === "undefined" || isMuted()) return;
  context ??= new AudioContext();
  const ctx = context;
  if (ctx.state === "suspended") void ctx.resume();
  const now = ctx.currentTime;
  if (kind === "check") {
    tone(ctx, 880, now, 0.09, 0.16);
    tone(ctx, 1175, now + 0.09, 0.12, 0.14);
  } else {
    click(ctx, now, kind === "capture" ? { gain: 0.55, frequency: 900, length: 0.09 } : { gain: 0.35, frequency: 1600, length: 0.05 });
  }
}

/** A wooden "tock": a burst of noise through a band-pass filter, fading fast. */
function click(ctx: AudioContext, at: number, { gain, frequency, length }: { gain: number; frequency: number; length: number }) {
  const buffer = ctx.createBuffer(1, Math.ceil(ctx.sampleRate * length), ctx.sampleRate);
  const data = buffer.getChannelData(0);
  for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / data.length) ** 3;
  const source = ctx.createBufferSource();
  source.buffer = buffer;
  const filter = ctx.createBiquadFilter();
  filter.type = "bandpass";
  filter.frequency.value = frequency;
  filter.Q.value = 1.2;
  const volume = ctx.createGain();
  volume.gain.value = gain;
  source.connect(filter).connect(volume).connect(ctx.destination);
  source.start(at);
}

function tone(ctx: AudioContext, frequency: number, at: number, length: number, gain: number) {
  const oscillator = ctx.createOscillator();
  oscillator.type = "triangle";
  oscillator.frequency.value = frequency;
  const volume = ctx.createGain();
  volume.gain.setValueAtTime(0, at);
  volume.gain.linearRampToValueAtTime(gain, at + 0.005);
  volume.gain.exponentialRampToValueAtTime(0.0001, at + length);
  oscillator.connect(volume).connect(ctx.destination);
  oscillator.start(at);
  oscillator.stop(at + length + 0.02);
}

function isMuted(): boolean {
  try {
    return window.localStorage.getItem(MUTE_KEY) === "1";
  } catch {
    return false;
  }
}

export function setMuted(muted: boolean): void {
  try {
    window.localStorage.setItem(MUTE_KEY, muted ? "1" : "0");
  } catch {
    // Storage blocked: the switch still works for this page.
  }
  listeners.forEach((l) => l());
}

/** Whether sounds are muted, kept in sync across components and tabs. */
export function useMuted(): boolean {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      window.addEventListener("storage", listener);
      return () => {
        listeners.delete(listener);
        window.removeEventListener("storage", listener);
      };
    },
    isMuted,
    () => false,
  );
}
