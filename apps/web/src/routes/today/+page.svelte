<script lang="ts">
  import { onMount } from 'svelte';
  import AudioControl from '$lib/AudioControl.svelte';

  type AudioAsset = { path: string };
  type Focus = { title: string; explanation: string; evidence: string; reference_audio: AudioAsset | null };
  type Sentence = { id: string; index: number; text: string; learning_audio: AudioAsset };
  type VocabularyItem = {
    lexical_item: string;
    surface_form: string;
    part_of_speech: string;
    french_definition: string;
    english_hint: string;
    source_sentence: string;
    audio: AudioAsset | null;
  };
  type Lesson = {
    id: string;
    title: string;
    level: string;
    source_title: string;
    source_url: string;
    article_text: string;
    core_vocabulary: VocabularyItem[];
    morphology_focus: Focus;
    pronunciation_focus: Focus;
    sentences: Sentence[];
    learning_audio: AudioAsset | null;
    natural_audio: AudioAsset | null;
  };
  type Profile = { id: number; display_name: string };
  type MasteryState = 'known' | 'review';
  type QualityRating = 'too_easy' | 'suitable' | 'too_hard' | 'irrelevant';
  type VocabularyProgress = {
    vocabulary_index: number;
    mastery_state: MasteryState | null;
    quality_rating: QualityRating | null;
  };
  type LessonProgress = {
    lesson_id: string;
    total_items: number;
    rated_items: number;
    known_items: number;
    completion_percent: number;
    mastery_percent: number;
    items: VocabularyProgress[];
  };

  let lesson: Lesson | null = null;
  let lessonUnavailable = false;
  let error = '';
  let profiles: Profile[] = [];
  let activeProfileId: number | null = null;
  let newProfileName = '';
  let profileError = '';
  let progress: LessonProgress | null = null;
  let saving = false;

  const profileStorageKey = 'summerday-profile-id';

  function audioUrl(asset: AudioAsset | null): string | null {
    return asset ? `/media/${asset.path}` : null;
  }

  function activeProfile(): Profile | undefined {
    return profiles.find((profile) => profile.id === activeProfileId);
  }

  function itemProgress(index: number): VocabularyProgress | undefined {
    return progress?.items.find((item) => item.vocabulary_index === index);
  }

  async function loadProgress(): Promise<void> {
    if (activeProfileId === null) {
      progress = null;
      return;
    }
    const response = await fetch(`/api/profiles/${activeProfileId}/lessons/today/progress`);
    if (!response.ok) throw new Error(`API returned ${response.status}`);
    progress = await response.json();
  }

  async function loadProfiles(): Promise<void> {
    const response = await fetch('/api/profiles');
    if (!response.ok) throw new Error(`API returned ${response.status}`);
    profiles = await response.json();
    const storedProfileId = Number(localStorage.getItem(profileStorageKey));
    activeProfileId = profiles.some((profile) => profile.id === storedProfileId)
      ? storedProfileId
      : profiles[0]?.id ?? null;
    if (activeProfileId !== null) localStorage.setItem(profileStorageKey, String(activeProfileId));
    await loadProgress();
  }

  async function selectProfile(): Promise<void> {
    profileError = '';
    try {
      if (activeProfileId === null) {
        localStorage.removeItem(profileStorageKey);
      } else {
        localStorage.setItem(profileStorageKey, String(activeProfileId));
      }
      await loadProgress();
    } catch (reason) {
      profileError = reason instanceof Error ? reason.message : 'Could not load profile progress.';
    }
  }

  async function createProfile(): Promise<void> {
    const displayName = newProfileName.trim();
    if (!displayName || saving) return;
    saving = true;
    profileError = '';
    try {
      const response = await fetch('/api/profiles', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ display_name: displayName })
      });
      if (!response.ok) {
        const body = await response.json();
        throw new Error(body.detail ?? `API returned ${response.status}`);
      }
      const profile: Profile = await response.json();
      profiles = [...profiles, profile];
      activeProfileId = profile.id;
      newProfileName = '';
      localStorage.setItem(profileStorageKey, String(profile.id));
      await loadProgress();
    } catch (reason) {
      profileError = reason instanceof Error ? reason.message : 'Could not create profile.';
    } finally {
      saving = false;
    }
  }

  async function updateProgress(
    index: number,
    update: { mastery_state?: MasteryState; quality_rating?: QualityRating; clear_quality_rating?: true }
  ): Promise<void> {
    if (activeProfileId === null || !lesson || saving) return;
    saving = true;
    profileError = '';
    try {
      const response = await fetch(`/api/profiles/${activeProfileId}/lessons/today/progress/${index}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ lesson_id: lesson.id, ...update })
      });
      if (!response.ok) {
        const body = await response.json();
        throw new Error(body.detail ?? `API returned ${response.status}`);
      }
      progress = await response.json();
    } catch (reason) {
      profileError = reason instanceof Error ? reason.message : 'Could not save progress.';
    } finally {
      saving = false;
    }
  }

  function updateQuality(index: number, event: Event): void {
    const quality = (event.currentTarget as HTMLSelectElement).value;
    if (quality) {
      void updateProgress(index, { quality_rating: quality as QualityRating });
    } else {
      void updateProgress(index, { clear_quality_rating: true });
    }
  }

  onMount(async () => {
    try {
      const response = await fetch('/api/lessons/today');
      if (response.status === 404) {
        lessonUnavailable = true;
        return;
      }
      if (!response.ok) throw new Error(`API returned ${response.status}`);
      lesson = await response.json();
      await loadProfiles();
    } catch (reason) {
      error = reason instanceof Error ? reason.message : 'Could not load today’s lesson.';
    }
  });
</script>

<svelte:head><title>Today’s French · SummerDay</title></svelte:head>

<main>
  {#if error}
    <p class="notice" role="alert">{error}</p>
  {:else if lessonUnavailable}
    <section class="notice" aria-labelledby="unavailable-heading">
      <h1 id="unavailable-heading">No lesson today</h1>
      <p>Today’s lesson has not been published yet.</p>
      <p><a href="/">Back to your learning calendar</a> · <a href="/alphabet">French alphabet pronunciation</a></p>
    </section>
  {:else if !lesson}
    <p class="notice">Loading today’s lesson…</p>
  {:else}
    <header>
      <p class="eyebrow">Today’s French · {lesson.level}</p>
      <h1>{lesson.title}</h1>
      <a href={lesson.source_url}>Source: {lesson.source_title} on Vikidia</a>
      <p><a href="/alphabet">French alphabet pronunciation</a></p>
      <div class="segment-audio">
        <AudioControl src={audioUrl(lesson.learning_audio)} label="Play learning-speed lesson" />
        {#if lesson.natural_audio}
          <AudioControl src={audioUrl(lesson.natural_audio)} label="Play natural-speed lesson" />
        {/if}
      </div>
    </header>

    <section class="learner" aria-label="Learner profile and score">
      <div>
        <p class="eyebrow">Your profile</p>
        <label>
          Active profile
          <select bind:value={activeProfileId} onchange={selectProfile} disabled={saving}>
            {#if profiles.length === 0}<option value={null}>Create a profile</option>{/if}
            {#each profiles as profile}<option value={profile.id}>{profile.display_name}</option>{/each}
          </select>
        </label>
      </div>
      <form onsubmit={(event) => { event.preventDefault(); void createProfile(); }}>
        <label>
          New profile
          <input bind:value={newProfileName} maxlength="40" placeholder="Your name" disabled={saving} />
        </label>
        <button type="submit" disabled={!newProfileName.trim() || saving}>Add profile</button>
      </form>
      {#if activeProfile() && progress}
        <div class="score" aria-live="polite">
          <strong>{activeProfile()?.display_name}</strong>
          <span>{progress.mastery_percent}% mastery · {progress.known_items}/{progress.rated_items || 0} known</span>
          <span>{progress.completion_percent}% of today rated</span>
        </div>
      {/if}
      {#if profileError}<p class="profile-error" role="alert">{profileError}</p>{/if}
    </section>

    <article lang="fr">{lesson.article_text}</article>

    <section>
      <h2>Sentences</h2>
      <div class="sentences">
        {#each lesson.sentences as sentence}
          <p lang="fr"><span>{sentence.text}</span> <AudioControl src={audioUrl(sentence.learning_audio)} label={`Play sentence ${sentence.index + 1}`} /></p>
        {/each}
      </div>
    </section>

    <section>
      <h2>Core vocabulary</h2>
      <div class="vocabulary">
        {#each lesson.core_vocabulary as item, index}
          <details>
            <summary><strong lang="fr">{item.lexical_item}</strong> <span>{item.part_of_speech}</span></summary>
            <p lang="fr">{item.french_definition}</p>
            <p class="context" lang="fr">{item.source_sentence}</p>
            <p>English hint: {item.english_hint}</p>
            <AudioControl src={audioUrl(item.audio)} label={`Play ${item.lexical_item}`} />
            {#if activeProfile()}
              <div class="rating" aria-label={`Rate ${item.lexical_item}`}>
                <p>Do you know it?</p>
                <button
                  class:chosen={itemProgress(index)?.mastery_state === 'known'}
                  onclick={() => void updateProgress(index, { mastery_state: 'known' })}
                  disabled={saving}
                >I know it</button>
                <button
                  class:chosen={itemProgress(index)?.mastery_state === 'review'}
                  onclick={() => void updateProgress(index, { mastery_state: 'review' })}
                  disabled={saving}
                >Review it</button>
                <label>
                  Vocabulary fit
                  <select
                    value={itemProgress(index)?.quality_rating ?? ''}
                    onchange={(event) => updateQuality(index, event)}
                    disabled={saving}
                  >
                    <option value="">Not rated</option>
                    <option value="too_easy">Too easy</option>
                    <option value="suitable">Good fit</option>
                    <option value="too_hard">Too hard</option>
                    <option value="irrelevant">Not useful</option>
                  </select>
                </label>
              </div>
            {/if}
          </details>
        {/each}
      </div>
    </section>

    <section class="focuses">
      <div>
        <p class="eyebrow">Morphology</p>
        <h2 lang="fr">{lesson.morphology_focus.title}</h2>
        <p lang="fr">{lesson.morphology_focus.explanation}</p>
      </div>
      <div>
        <p class="eyebrow">Pronunciation</p>
        <h2 lang="fr">{lesson.pronunciation_focus.title}</h2>
        <p lang="fr">{lesson.pronunciation_focus.explanation}</p>
        <AudioControl src={audioUrl(lesson.pronunciation_focus.reference_audio)} label="Play pronunciation focus" />
      </div>
    </section>
  {/if}
</main>

<style>
  :global(*) { box-sizing: border-box; }
  :global(body) { margin: 0; color: #183028; background: #f5f0e6; font-family: system-ui, sans-serif; }
  main { width: min(68rem, calc(100% - 2rem)); margin: auto; padding: 4rem 0; }
  header { margin-bottom: 2rem; }
  .segment-audio { display: flex; gap: .7rem; margin-top: 1rem; flex-wrap: wrap; }
  .learner { display: grid; grid-template-columns: repeat(auto-fit, minmax(15rem, 1fr)); gap: 1rem; margin: 2rem 0; padding: 1.2rem; border: 1px solid #d9d0bf; border-radius: 1rem; background: #fffdf8; }
  .learner label, .learner form { display: grid; gap: .4rem; }
  .learner input, .learner select { min-height: 2.25rem; padding: .35rem .5rem; border: 1px solid #b9b0a1; border-radius: .45rem; font: inherit; }
  .learner button, .rating button { min-height: 2.25rem; padding: .35rem .65rem; border: 1px solid #8a3c2e; border-radius: .45rem; background: #fffdf8; color: #8a3c2e; font: inherit; cursor: pointer; }
  .learner button:disabled, .rating button:disabled, .rating select:disabled { cursor: wait; opacity: .65; }
  .score { display: grid; align-content: center; gap: .25rem; }
  .score span, .profile-error { color: #586760; }
  .profile-error { grid-column: 1 / -1; margin: 0; }
  h1 { margin: 0; font-size: clamp(3rem, 9vw, 6rem); line-height: 1; }
  h2 { margin-top: 0; }
  a { color: #8a3c2e; }
  article { padding: 2rem; border-radius: 1.2rem; background: #fffdf8; font: 1.35rem/1.8 Georgia, serif; }
  section { margin-top: 3rem; }
  .eyebrow { margin-bottom: .5rem; color: #a34332; font-weight: 750; letter-spacing: .08em; text-transform: uppercase; }
  .vocabulary { display: grid; grid-template-columns: repeat(auto-fit, minmax(18rem, 1fr)); gap: .8rem; }
  details, .focuses > div { padding: 1.2rem; border: 1px solid #d9d0bf; border-radius: 1rem; background: #fffdf8; }
  summary { cursor: pointer; }
  summary span { float: right; color: #65736d; font-size: .85rem; }
  .context { color: #586760; font-style: italic; }
  .rating { display: flex; flex-wrap: wrap; gap: .5rem; align-items: end; margin-top: 1rem; }
  .rating p { width: 100%; margin: 0; font-weight: 700; }
  .rating label { display: grid; gap: .25rem; color: #586760; font-size: .9rem; }
  .rating select { min-height: 2.25rem; padding: .25rem; border: 1px solid #b9b0a1; border-radius: .45rem; background: #fffdf8; font: inherit; }
  .rating .chosen { background: #8a3c2e; color: #fffdf8; }
  .sentences { display: grid; gap: .5rem; }
  .sentences p { display: flex; justify-content: space-between; align-items: center; gap: 1rem; margin: 0; padding: .8rem 1rem; border-radius: .8rem; background: #fffdf8; }
  .focuses { display: grid; grid-template-columns: repeat(auto-fit, minmax(18rem, 1fr)); gap: 1rem; }
  .notice { padding: 1rem; border-radius: .8rem; background: #fffdf8; }
</style>
