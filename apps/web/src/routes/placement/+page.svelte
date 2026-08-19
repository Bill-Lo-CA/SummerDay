<script lang="ts">
  import { onMount } from 'svelte';

  type Profile = { id: number; display_name: string };
  type PlacementResult = {
    session_id: number;
    language_code: string;
    vocabulary_ability: number;
    ability_confidence: number;
    display_cefr: string;
    answered_items: number;
    provider_name: string;
    provider_version: string;
    completed_at: string;
  };

  const profileStorageKey = 'summerday-profile-id';
  let profiles: Profile[] = [];
  let activeProfileId: number | null = null;
  let newProfileName = '';
  let languageCode = 'fr';
  let vocabularyAbility = 50;
  let abilityConfidence = 0.5;
  let results: PlacementResult[] = [];
  let error = '';
  let saving = false;

  async function loadResults(): Promise<void> {
    if (activeProfileId === null) {
      results = [];
      return;
    }
    const response = await fetch(`/api/profiles/${activeProfileId}/placements`);
    if (!response.ok) throw new Error(`API returned ${response.status}`);
    results = await response.json();
  }

  async function loadProfiles(): Promise<void> {
    const response = await fetch('/api/profiles');
    if (!response.ok) throw new Error(`API returned ${response.status}`);
    profiles = await response.json();
    const storedProfileId = Number(localStorage.getItem(profileStorageKey));
    activeProfileId = profiles.some((profile) => profile.id === storedProfileId)
      ? storedProfileId
      : profiles[0]?.id ?? null;
    await loadResults();
  }

  async function selectProfile(): Promise<void> {
    if (activeProfileId !== null) localStorage.setItem(profileStorageKey, String(activeProfileId));
    await loadResults();
  }

  async function createProfile(): Promise<void> {
    const displayName = newProfileName.trim();
    if (!displayName || saving) return;
    saving = true;
    error = '';
    try {
      const response = await fetch('/api/profiles', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ display_name: displayName })
      });
      if (!response.ok) throw new Error((await response.json()).detail ?? `API returned ${response.status}`);
      const profile: Profile = await response.json();
      profiles = [...profiles, profile];
      activeProfileId = profile.id;
      newProfileName = '';
      localStorage.setItem(profileStorageKey, String(profile.id));
      await loadResults();
    } catch (reason) {
      error = reason instanceof Error ? reason.message : 'Could not create profile.';
    } finally {
      saving = false;
    }
  }

  async function savePlacement(): Promise<void> {
    if (activeProfileId === null || saving) return;
    saving = true;
    error = '';
    try {
      const response = await fetch(`/api/profiles/${activeProfileId}/placements/manual`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          language_code: languageCode,
          vocabulary_ability: vocabularyAbility,
          ability_confidence: abilityConfidence
        })
      });
      if (!response.ok) throw new Error((await response.json()).detail ?? `API returned ${response.status}`);
      results = [await response.json(), ...results];
    } catch (reason) {
      error = reason instanceof Error ? reason.message : 'Could not save placement.';
    } finally {
      saving = false;
    }
  }

  onMount(() => { void loadProfiles().catch((reason) => { error = reason.message; }); });
</script>

<svelte:head><title>Vocabulary placement · SummerDay</title></svelte:head>

<main>
  <p class="eyebrow">Vocabulary placement</p>
  <h1>Set your starting point</h1>
  <p class="intro">This saves a continuous estimate. You can retake it later; previous results stay in your history.</p>

  <section>
    <label>
      Profile
      <select bind:value={activeProfileId} onchange={() => void selectProfile()} disabled={saving}>
        {#if profiles.length === 0}<option value={null}>Create a profile first</option>{/if}
        {#each profiles as profile}<option value={profile.id}>{profile.display_name}</option>{/each}
      </select>
    </label>
    <form onsubmit={(event) => { event.preventDefault(); void createProfile(); }}>
      <label>
        New profile
        <input bind:value={newProfileName} maxlength="40" placeholder="Your name" disabled={saving} />
      </label>
      <button type="submit" disabled={!newProfileName.trim() || saving}>Add profile</button>
    </form>
  </section>

  {#if activeProfileId !== null}
    <section>
      <label>
        Language
        <select bind:value={languageCode} disabled={saving}>
          <option value="fr">French</option>
          <option value="en">English</option>
        </select>
      </label>
      <label>
        Vocabulary ability: {vocabularyAbility}
        <input type="range" min="0" max="100" step="1" bind:value={vocabularyAbility} disabled={saving} />
      </label>
      <label>
        Confidence: {Math.round(abilityConfidence * 100)}%
        <input type="range" min="0" max="1" step="0.1" bind:value={abilityConfidence} disabled={saving} />
      </label>
      <button onclick={() => void savePlacement()} disabled={saving}>Save placement</button>
    </section>
  {/if}

  {#if error}<p class="error" role="alert">{error}</p>{/if}

  <section>
    <h2>Placement history</h2>
    {#if results.length === 0}
      <p>No placement saved yet.</p>
    {:else}
      <ul>
        {#each results as result}
          <li>{result.language_code.toUpperCase()} · {result.display_cefr} · score {result.vocabulary_ability} · {Math.round(result.ability_confidence * 100)}% confidence</li>
        {/each}
      </ul>
    {/if}
  </section>

  <p><a href="/">Back to learning calendar</a></p>
</main>

<style>
  :global(*) { box-sizing: border-box; }
  :global(body) { margin: 0; color: #183028; background: #f5f0e6; font-family: system-ui, sans-serif; }
  main { width: min(42rem, calc(100% - 2rem)); margin: auto; padding: 4rem 0; }
  h1 { margin: 0; font-size: clamp(2.7rem, 9vw, 5rem); line-height: 1; }
  section { display: grid; gap: 1rem; margin: 2rem 0; padding: 1.2rem; border: 1px solid #d9d0bf; border-radius: 1rem; background: #fffdf8; }
  label, form { display: grid; gap: .4rem; }
  input, select, button { min-height: 2.25rem; font: inherit; }
  input, select { padding: .35rem .5rem; border: 1px solid #b9b0a1; border-radius: .45rem; }
  button { width: fit-content; padding: .35rem .65rem; border: 1px solid #8a3c2e; border-radius: .45rem; background: #fffdf8; color: #8a3c2e; cursor: pointer; }
  button:disabled { cursor: wait; opacity: .65; }
  .eyebrow { margin: 0 0 .5rem; color: #a34332; font-weight: 750; letter-spacing: .08em; text-transform: uppercase; }
  .intro, .error { color: #586760; }
  .error { color: #8a3c2e; }
  a { color: #8a3c2e; }
</style>
