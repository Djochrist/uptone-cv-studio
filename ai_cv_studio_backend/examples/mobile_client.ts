// Exemple React Native / Expo.
// Le token vient de ta session Supabase Auth. Pour le prototype local,
// utilise "local-dev-token" uniquement avec AUTH_MODE=demo sur ton serveur local.

const API_BASE_URL = "http://localhost:8000";

type ToolResult<T = any> = {
  tool_name: string;
  result: T;
};

export async function callTool<T = any>(
  toolName: string,
  args: Record<string, unknown>,
  accessToken: string
): Promise<ToolResult<T>> {
  const response = await fetch(
    `${API_BASE_URL}/v1/tools/${encodeURIComponent(toolName)}/execute`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ arguments: args }),
    }
  );

  const payload = await response.json();
  if (!response.ok) {
    throw new Error(
      typeof payload.detail === "string"
        ? payload.detail
        : JSON.stringify(payload.detail ?? payload)
    );
  }
  return payload;
}

// À appeler uniquement après que le candidat a appuyé sur le bouton
// de confirmation affiché dans l'interface. `args` doit être exactement
// le même objet que celui transmis ensuite à callTool.
export async function confirmToolAction(
  toolName: string,
  args: Record<string, unknown>,
  accessToken: string
): Promise<{ confirmation_ref: string; expires_in_seconds: number }> {
  const response = await fetch(`${API_BASE_URL}/v1/confirmations`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ tool_name: toolName, arguments: args }),
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(JSON.stringify(payload.detail ?? payload));
  return payload;
}

export async function addConfirmedExperience(
  experienceArgs: Record<string, unknown>,
  accessToken: string
) {
  // L'écran doit présenter experienceArgs au candidat et obtenir son accord
  // AVANT d'appeler cette fonction.
  await confirmToolAction("add_cv_experience", experienceArgs, accessToken);
  return callTool("add_cv_experience", experienceArgs, accessToken);
}

export async function uploadProfilePhoto(
  imagePickerAsset: { uri: string; fileName?: string | null; mimeType?: string | null },
  accessToken: string
) {
  const form = new FormData();
  form.append("file", {
    uri: imagePickerAsset.uri,
    name: imagePickerAsset.fileName || "profile-photo.jpg",
    type: imagePickerAsset.mimeType || "image/jpeg",
  } as any);

  const response = await fetch(`${API_BASE_URL}/v1/assets/photo`, {
    method: "POST",
    headers: { Authorization: `Bearer ${accessToken}` },
    body: form,
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(JSON.stringify(payload.detail ?? payload));
  return payload as {
    asset_id: string;
    mime_type: string;
    width: number;
    height: number;
  };
}

// Exemple d'utilisation avec expo-image-picker :
// const result = await ImagePicker.launchImageLibraryAsync({
//   mediaTypes: ["images"], allowsEditing: true, quality: 0.9
// });
// if (!result.canceled) await uploadProfilePhoto(result.assets[0], accessToken);

// Pour confirmer un export après avoir affiché le PDF d'aperçu :
export async function approvePreviewExport(previewRef: string, accessToken: string) {
  const response = await fetch(
    `${API_BASE_URL}/v1/previews/${encodeURIComponent(previewRef)}/approve-export`,
    { method: "POST", headers: { Authorization: `Bearer ${accessToken}` } }
  );
  const payload = await response.json();
  if (!response.ok) throw new Error(JSON.stringify(payload.detail ?? payload));
  return payload as { confirmation_ref: string; expires_in_seconds: number };
}

// Récupérer le brouillon courant :
export async function getCurrentDraft(accessToken: string) {
  const response = await fetch(`${API_BASE_URL}/v1/cv/draft`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(JSON.stringify(payload.detail ?? payload));
  return payload;
}


// Gestion de l'action demandée par l'agent après request_profile_photo_upload.
// Installer avec : npx expo install expo-image-picker
// import * as ImagePicker from "expo-image-picker";
export async function handlePhotoPickerAction(
  toolResult: any,
  accessToken: string,
  ImagePicker: any
) {
  const action = toolResult?.result?.client_action;
  if (action?.type !== "open_media_picker") return null;

  const picker =
    action.source === "camera"
      ? await ImagePicker.launchCameraAsync({ quality: 0.9, allowsEditing: true })
      : await ImagePicker.launchImageLibraryAsync({
          mediaTypes: ["images"],
          quality: 0.9,
          allowsEditing: true,
        });

  if (picker.canceled || !picker.assets?.[0]) return null;
  return uploadProfilePhoto(picker.assets[0], accessToken);
}

// Une fois l'export PDF créé, construire une URL absolue pour Expo.
// Pour afficher le document, utiliser un lecteur PDF ou expo-sharing.
export function getPdfUrl(path: string) {
  return `${API_BASE_URL}${path}`;
}
