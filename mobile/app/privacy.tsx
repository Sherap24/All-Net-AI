import React from 'react';
import { Text, View } from 'react-native';
import { ACCOUNTS } from '../src/api/config';
import { DEMO } from '../src/lib/demo';
import { SENDS_ITSELF } from '../src/lib/feedback';
import { Screen } from '../src/components/ui';
import { colors, font, space } from '../src/theme';

// src/film/results.ts decides what is in the file.
const SENDING: [string, string[]] = ['"Send feedback"', [
  SENDS_ITSELF
    ? 'Nothing is sent until you tap Send. Then what you wrote and your shot results go to us by email, through a Google service.'
    : 'This makes a file and opens your phone\'s share screen. You choose the app and the person it goes to. Nothing is sent until you do.',
  'Your shot results are the date, length and picture size of each of your videos, where you marked the rim, and the time and call of every shot, including calls you changed or removed. Shot types and session notes are not part of it. The app version, your phone\'s system version and a random number made for this copy of the app go with them.',
  SENDS_ITSELF
    ? 'We never get your videos or pictures, your name (unless you write it) or your location. Google handles the message and can see your internet address.'
    : 'It has no video, no picture, no location, and no name unless you write it. The app or email you send it with may show us your name or address.',
  'We use it to see who keeps playing, to fix problems and to improve the shot calls.',
]];

const CLIPS = 'A clip you save goes to your phone\'s gallery, where other apps can see it. A spreadsheet you export goes where you send it, with your notes in it. We receive neither.';

// Every sentence here describes what the code does today. When you change what is stored, sent or
// deleted (server/app/worker.py, server/app/routes, server/export_labels.py), change this too.
// This is the text of a build with a server (ACCOUNTS in src/api/config.ts). PHONE_ONLY below is the other one.
const WITH_ACCOUNTS: Array<[string, string[]]> = [
  ['What we collect', [
    'Your account: email, name, birth year and a scrambled form of your password.',
    'Your videos, with their sound and file name, plus anything you type about a session or a shot.',
    'Details your camera app wrote into the video file. These can include where and when it was filmed and your phone model. They go when the original goes.',
    'What we make from a video: the shot list, stats, form measurements, pictures and clips.',
    'Your corrections, and the shots you tell us we missed.',
    'Usage events, like opening the app, uploading a video or correcting a shot. They include details such as file size and the kind of phone system.',
    'Your IP address, the internet address your phone connects from.',
  ]],
  ['Why we use it', [
    'Your account lets you sign in. Your videos and corrections give you your shot results and history.',
    'Usage events show us what works in the beta. Your IP address helps us limit abuse, such as password guessing. It can also appear in our server logs.',
  ]],
  ['What happens to your video', [
    'The app sends your video to our server, and the analysis runs there.',
    'We delete the original video when the analysis finishes. If the analysis fails, we delete it then. If you never start the analysis, we delete it after about 24 hours.',
    'If you opted in to training, we keep the original. The next section explains that.',
  ]],
  ['What we keep after the analysis', [
    'We keep a full copy of your video with our markings drawn on it. We also keep a short clip and a picture of each shot, your stats and your form measurements.',
    'The marked copy and the clips have no sound. They still show you and anyone else in the picture.',
    'We keep all of this until you delete the session or your account.',
  ]],
  ['Training, only if you opt in', [
    'Training is off unless you turn on "Help improve the model".',
    'While it is on, we keep the original of each video that finishes its analysis, with sound. We may use those videos to train the model. If an analysis fails, we delete that original after about 24 hours.',
    'We may also use your corrections and shot notes from all your sessions, including older ones.',
    'You can turn it off in Profile at any time. We then delete the originals we kept on the server and leave you out of new training exports.',
    'Corrections we already exported are separate files. They hold your account number, video file name, corrections and shot notes. We do not add your name or email to them. Turning training off or deleting your account does not remove them automatically. It also does not undo training that already happened.',
  ]],
  ['Deleting your data', [
    'Delete a session to remove its video files, results and corrections from our server. If an analysis is running, its last files go when it stops.',
    'Delete your account in Profile to remove your account, all your sessions, corrections, notes, usage events and stored files.',
    'Three things can remain after that: training files we already exported, server backups made earlier, and server logs with IP addresses and account numbers. The app does not remove these automatically.',
  ]],
  ['Videos you film under "Your shots"', [
    'These videos are recorded without sound and saved in the app\'s own storage on your phone. Videos you choose from your library are copied there as they are.',
    'We do not receive the videos. The rim you mark and the shots you call stay on your phone too, unless you send them with "Send feedback".',
    'Delete a video in the app to remove it. You can also delete only the video and keep its results. Removing the app removes all of them, and we cannot get them back.',
    CLIPS,
  ]],
  SENDING,
  ['What stays on your phone', [
    'In the phone app, a video you record or pick can be copied into the app\'s temporary storage. We do not delete that copy for you. Your phone may clear it when space runs low. Removing the app clears it too.',
    'Pictures of your shots can stay in the app\'s temporary storage after you sign out or delete a session. Removing the app clears them.',
    'Your sign-in, name, email, daily goal and server address are saved on this phone.',
    'The sample session is made up. The calls you make in it stay on this phone and are not sent to us.',
  ]],
  ['Other servers', [
    'The app lets you connect to a server you choose. If someone else runs that server, they hold your data and their rules apply.',
  ]],
  ['Age', [
    'You must be 13 or older. We ask for your birth year and check only that. We do not check your exact birthday or any proof of age.',
  ]],
  ['No ads and no sale', [
    'The app shows no ads. We do not sell your data. The app has no outside analytics or ad trackers.',
  ]],
  ['Beta estimates', [
    'Made and missed calls, make % and form numbers are estimates from a computer model. They are sometimes wrong. When the model cannot tell, the shot is marked uncertain. You can correct any call.',
  ]],
];

/** A build without a server: src/film, src/lib/feedback.ts and the sample are all there is. */
const PHONE_ONLY: Array<[string, string[]]> = [
  ['In short', [
    'This version has no accounts and no server. Your videos stay on your phone, and we receive nothing unless you send it to us.',
  ]],
  ['Your videos', [
    'Videos you film here are recorded without sound and saved in the app\'s own storage on your phone. Videos you choose from your library are copied there as they are.',
    'The app looks for your shots on the phone itself. The rim you mark and the calls are saved next to the video.',
    'Film only people who are happy to be filmed.',
  ]],
  SENDING,
  ['Deleting and losing data', [
    'Delete a video in the app to remove it and its shots, or delete only the video and keep its results.',
    CLIPS,
    'Everything is only on this phone. If you remove the app, or lose the phone, your videos and results are gone and we cannot get them back.',
    'Copies of videos you picked, pictures of shots and the last results files can stay in the app\'s temporary storage. Your phone may clear it when space runs low. Removing the app clears it too.',
    SENDS_ITSELF
      ? 'To have feedback you sent deleted, send another one that asks for it from the same phone.'
      : 'To have results you sent us deleted, ask us in the same place you sent them.',
  ]],
  ['The sample session', [
    'It is made up. The calls you make in it stay on this phone and are not part of the results you send.',
  ]],
  ['Age', [
    'You must be 13 or older to use Airball.',
  ]],
  ['No ads and no sale', [
    'The app shows no ads. We do not sell your data. The app has no outside analytics or ad trackers.',
  ]],
  ['Beta estimates', [
    'Made and missed calls are estimates from a computer model. They are sometimes wrong. When the app cannot tell, it asks you. You can correct any call.',
  ]],
];

/** The web demo: the sample is all there is. */
const DEMO_ONLY: Array<[string, string[]]> = [
  ['In short', [
    'This is a demo of Airball. It has no accounts, and we receive nothing from it. You cannot add a video here.',
  ]],
  ['The sample session', [
    'The player, the court, the shots and the numbers are made up. No video is analyzed.',
    'The calls you make are saved in this browser only. "Start the sample over" clears them, and so does clearing this site\'s data.',
  ]],
  ['No ads and no trackers', [
    'The demo shows no ads and has no analytics. As with any website, the company that hosts it can see your internet address.',
  ]],
];

export default function Privacy() {
  return (
    <Screen testID="screen-privacy" edges={['bottom']}>
      <Text style={[font.h1, { marginBottom: space.lg }]}>{DEMO ? 'Privacy' : 'Privacy & beta terms'}</Text>
      {(DEMO ? DEMO_ONLY : ACCOUNTS ? WITH_ACCOUNTS : PHONE_ONLY).map(([h, paragraphs]) => (
        <View key={h} style={{ marginBottom: space.lg }}>
          <Text accessibilityRole="header" style={[font.h3, { marginBottom: 4 }]}>{h}</Text>
          {paragraphs.map((p) => (
            <Text key={p} style={[font.body, { color: colors.textMuted, lineHeight: 22, marginBottom: space.sm }]}>{p}</Text>
          ))}
        </View>
      ))}
    </Screen>
  );
}
