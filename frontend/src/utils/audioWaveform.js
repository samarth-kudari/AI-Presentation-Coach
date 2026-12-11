/**
 * Client-side high-resolution Web Audio waveform extractor.
 *
 * Uses the browser's built-in AudioContext to decode the exact audio track of an
 * uploaded .mp4, .webm, or .wav file into 180 fine-grained envelope bars (~1-2s
 * precision on a 5-minute video instead of coarse 6-second averages).
 */

function percentile(sortedArr, pct) {
  if (!sortedArr.length) return 0;
  const idx = Math.min(
    sortedArr.length - 1,
    Math.max(0, Math.floor((pct / 100) * (sortedArr.length - 1)))
  );
  return sortedArr[idx];
}

export async function extractHighResWaveformBars(fileOrBlob) {
  if (!fileOrBlob || fileOrBlob.size === 0 || fileOrBlob.size > 90 * 1024 * 1024) {
    return null;
  }

  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return null;

  const audioCtx = new AudioCtx();
  try {
    const arrayBuf = await fileOrBlob.arrayBuffer();
    const audioBuffer = await audioCtx.decodeAudioData(arrayBuf);
    const totalDuration = audioBuffer.duration;
    const sampleRate = audioBuffer.sampleRate;
    const length = audioBuffer.length;

    if (!Number.isFinite(totalDuration) || totalDuration <= 0 || length === 0) {
      return null;
    }

    // Mix down to mono float samples without extra intermediate allocations
    const ch0 = audioBuffer.getChannelData(0);
    const ch1 = audioBuffer.numberOfChannels > 1 ? audioBuffer.getChannelData(1) : null;

    const numBars = totalDuration < 25 ? 80 : 180;
    const samplesPerBar = Math.max(1, Math.floor(length / numBars));
    const subLen = Math.max(1, Math.round(0.03 * sampleRate)); // 30 ms sub-windows

    const envList = new Float32Array(numBars);
    const lowList = new Float32Array(numBars);

    for (let b = 0; b < numBars; b += 1) {
      const startSample = b * samplesPerBar;
      const endSample = b === numBars - 1 ? length : Math.min(length, (b + 1) * samplesPerBar);
      const subRms = [];

      for (let pos = startSample; pos < endSample; pos += subLen) {
        const subEnd = Math.min(endSample, pos + subLen);
        const count = subEnd - pos;
        if (count <= 0) break;

        let sumSq = 0;
        for (let i = pos; i < subEnd; i += 1) {
          const val = ch1 ? 0.5 * (ch0[i] + ch1[i]) : ch0[i];
          sumSq += val * val;
        }
        subRms.push(Math.sqrt(sumSq / count));
      }

      if (subRms.length === 0) {
        envList[b] = 0;
        lowList[b] = 0;
        continue;
      }

      const meanRms = subRms.reduce((acc, v) => acc + v, 0) / subRms.length;
      subRms.sort((a, bVal) => a - bVal);
      const p85 = percentile(subRms, 85);
      const p15 = percentile(subRms, 15);

      envList[b] = 0.6 * p85 + 0.4 * meanRms;
      lowList[b] = p15;
    }

    const sortedEnv = Array.from(envList).sort((a, b) => a - b);
    const noiseFloor = percentile(sortedEnv, 5) * 0.7;
    const adjEnv = envList.map((v) => Math.max(0, v - noiseFloor));
    const adjLow = lowList.map((v) => Math.max(0, v - noiseFloor));

    const sortedAdj = Array.from(adjEnv).sort((a, b) => a - b);
    let refPeak = percentile(sortedAdj, 96);
    if (refPeak <= 1e-6) {
      refPeak = sortedAdj[sortedAdj.length - 1] || 1;
    }

    const barDuration = totalDuration / numBars;
    const bars = [];
    for (let b = 0; b < numBars; b += 1) {
      const start = b * barDuration;
      const end = (b + 1) * barDuration;
      const amp = Math.pow(Math.min(1, Math.max(0, adjEnv[b] / refPeak)), 0.85);
      const quietAmp = Math.pow(Math.min(1, Math.max(0, adjLow[b] / refPeak)), 0.85);
      bars.push({
        start,
        end,
        timestamp: Number(((start + end) / 2).toFixed(3)),
        amplitude: Number(amp.toFixed(4)),
        quietAmplitude: Number(quietAmp.toFixed(4)),
        is_long_pause: false,
      });
    }

    return bars;
  } catch {
    return null;
  } finally {
    await audioCtx.close().catch(() => {});
  }
}

/**
 * Overlay classified backend pauses (Micro, Emphasis, Transition, Reflection, Extended)
 * onto high-resolution local waveform bars so every bar reflects its exact pause role.
 */
export function mergeWaveformWithPauses(
  localBars,
  pauseEvents = [],
  pauseTimestamps = []
) {
  if (!localBars?.length) return null;

  const normalizedEvents =
    pauseEvents && pauseEvents.length > 0
      ? pauseEvents
      : (pauseTimestamps || []).map(([pStart, pEnd]) => ({
          type: pEnd - pStart >= 3.4 ? "reflection" : pEnd - pStart >= 2.25 ? "transition" : "emphasis",
          label: pEnd - pStart >= 3.4 ? "Reflection / Question" : pEnd - pStart >= 2.25 ? "Transition pause" : "Emphasis pause",
          sweet_spot: pEnd - pStart >= 3.4 ? "3 – 5 sec" : pEnd - pStart >= 2.25 ? "2 – 4 sec" : "1.5 – 3 sec",
          start: pStart,
          end: pEnd,
        }));

  return localBars.map((bar) => {
    const barDur = Math.max(1e-4, bar.end - bar.start);
    let matchedEvent = null;

    for (const ev of normalizedEvents) {
      const overlap = Math.min(bar.end, ev.end) - Math.max(bar.start, ev.start);
      if (overlap <= 0) continue;
      const pMid = 0.5 * (ev.start + ev.end);
      if ((bar.start <= pMid && pMid < bar.end) || overlap >= Math.min(0.45 * barDur, 0.9)) {
        matchedEvent = ev;
        break;
      }
    }

    const pauseType = matchedEvent ? matchedEvent.type : null;
    const isLongPause = pauseType !== null && pauseType !== "micro";

    return {
      amplitude: matchedEvent ? bar.quietAmplitude : bar.amplitude,
      is_long_pause: isLongPause,
      pause_type: pauseType,
      pause_label: matchedEvent ? `${matchedEvent.label} (${matchedEvent.sweet_spot})` : null,
      timestamp: bar.timestamp,
    };
  });
}
