import { Directory, Filesystem } from "@capacitor/filesystem";
import { FileOpener } from "@capacitor-community/file-opener";

export const SUMMARY_CACHE_DIR = "summaries";

export type FileOpenErrorCode = "no_viewer" | "open_failed";

export class NativeFileOpenError extends Error {
  readonly code: FileOpenErrorCode;
  constructor(code: FileOpenErrorCode, message?: string) {
    super(message ?? code);
    this.name = "NativeFileOpenError";
    this.code = code;
  }
}

export interface NativeFileBridge {
  openSummaryPdf(summaryId: string, pdf: Blob): Promise<void>;
  openDownloadedFile(fileName: string, contentType: string, data: Blob): Promise<void>;
  clearSummaryCache(): Promise<void>;
}

export async function blobToBase64(blob: Blob): Promise<string> {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  const chunk = 0x8000;
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += chunk) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + chunk));
  }
  return btoa(binary);
}

function safeSegment(raw: string): string {
  const cleaned = raw.replace(/[^a-zA-Z0-9._-]/g, "_").replace(/^\.+/, "");
  return cleaned || "document";
}

function isNoViewerError(error: unknown): boolean {
  if (!error || typeof error !== "object") return false;
  const code = "code" in error ? String((error as { code?: unknown }).code ?? "") : "";
  const message =
    "message" in error ? String((error as { message?: unknown }).message ?? "") : "";
  return (
    // FILE_NOT_SUPPORTED of the file opener plugin. "9" means that the file does not exist.
    code === "8" ||
    /no[_\s-]*app|no application|activitynotfound|cannot open|no viewer/i.test(
      `${code} ${message}`,
    )
  );
}

function isMissingDirectoryError(error: unknown): boolean {
  if (!error || typeof error !== "object") return false;
  const code = "code" in error ? String((error as { code?: unknown }).code ?? "").trim() : "";
  if (code) {
    return /^(?:ENOENT|NOT_FOUND|OS-PLUG-FILE-0008)$/i.test(code);
  }
  const message =
    "message" in error ? String((error as { message?: unknown }).message ?? "") : "";
  return /does not exist|no such file|directory.*not found|file.*not found/i.test(message);
}

export interface FilePluginDeps {
  writeFile: typeof Filesystem.writeFile;
  rmdir: typeof Filesystem.rmdir;
  open: typeof FileOpener.open;
}

export function createCapacitorFileBridge(
  deps: FilePluginDeps = {
    writeFile: (options) => Filesystem.writeFile(options),
    rmdir: (options) => Filesystem.rmdir(options),
    open: (options) => FileOpener.open(options),
  },
): NativeFileBridge {
  let cacheEpoch = 0;

  async function writeAndOpen(path: string, contentType: string, blob: Blob) {
    const started = cacheEpoch;
    const data = await blobToBase64(blob);
    if (started !== cacheEpoch) return;
    const written = await deps.writeFile({
      path,
      data,
      directory: Directory.Cache,
      recursive: true,
    });
    if (started !== cacheEpoch) {
      await deps
        .rmdir({ path: SUMMARY_CACHE_DIR, directory: Directory.Cache, recursive: true })
        .catch(() => undefined);
      return;
    }
    try {
      await deps.open({ filePath: written.uri, contentType });
    } catch (error) {
      if (isNoViewerError(error)) {
        throw new NativeFileOpenError("no_viewer", "No PDF viewer installed");
      }
      throw new NativeFileOpenError("open_failed", "Could not open cached file");
    }
  }

  return {
    openSummaryPdf(summaryId: string, pdf: Blob) {
      return writeAndOpen(
        `${SUMMARY_CACHE_DIR}/${safeSegment(summaryId)}.pdf`,
        "application/pdf",
        pdf,
      );
    },
    openDownloadedFile(fileName: string, contentType: string, data: Blob) {
      return writeAndOpen(
        `${SUMMARY_CACHE_DIR}/${safeSegment(fileName)}`,
        contentType,
        data,
      );
    },
    async clearSummaryCache() {
      cacheEpoch += 1;
      try {
        await deps.rmdir({
          path: SUMMARY_CACHE_DIR,
          directory: Directory.Cache,
          recursive: true,
        });
      } catch (error) {
        // Missing cache folder on logout is expected when no file was cached.
        if (isMissingDirectoryError(error)) return;
        throw error;
      }
    },
  };
}

export function contentTypeForFileName(fileName: string): string {
  const lower = fileName.toLowerCase();
  if (lower.endsWith(".docx")) {
    return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  }
  if (lower.endsWith(".pptx")) {
    return "application/vnd.openxmlformats-officedocument.presentationml.presentation";
  }
  return "application/pdf";
}
