import { type ReactNode, useEffect, useState } from 'react'
import { Link } from 'react-router'

import { DownloadIcon } from '@/components/icons'
import { LanguageToggle } from '@/components/LanguageToggle'
import { PimsLogo } from '@/components/PimsLogo'
import { PoweredBy } from '@/components/PoweredBy'
import { staticJson } from '@/lib/api/client'
import { msg, type Tr, useTr } from '@/lib/i18n/tr'
import { isIos, registerServiceWorker, UntrustedCertificateError } from '@/lib/push/device'

/** /ca/info.json, written by ./run.sh when the server uses its own certificate authority. */
interface CaInfo {
  mode: 'mkcert'
  ca_name: string
  ca_fingerprint_sha256: string
  ca_expires: string
  names: string[]
}

const CA_FILE = '/ca/pims-root-ca.crt'
const FILE_NAME = 'pims-root-ca.crt'

type Platform = 'android' | 'ios' | 'windows' | 'linux'
type Trust = 'checking' | 'trusted' | 'untrusted' | 'unknown'

function detectPlatform(): Platform | null {
  const ua = globalThis.navigator?.userAgent ?? ''
  if (isIos()) return 'ios'
  if (/Android/.test(ua)) return 'android'
  if (/Windows/.test(ua)) return 'windows'
  if (/Linux|CrOS/.test(ua)) return 'linux'
  return null
}

/** A browser only runs the service worker of a site whose certificate it
 *  really trusts, so registering it is an honest test. */
function useTrust(): Trust {
  const [trust, setTrust] = useState<Trust>('checking')
  useEffect(() => {
    if (!('serviceWorker' in navigator)) return setTrust('unknown')
    registerServiceWorker().then(
      () => setTrust('trusted'),
      (error: unknown) =>
        setTrust(error instanceof UntrustedCertificateError ? 'untrusted' : 'unknown'),
    )
  }, [])
  return trust
}

function Steps({ children }: { children: ReactNode }) {
  return <ol className="list-decimal space-y-2 ps-5 text-sm text-neutral-700">{children}</ol>
}

function Mono({ children }: { children: ReactNode }) {
  return (
    <code dir="ltr" className="rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-[0.8rem] break-all text-neutral-800">
      {children}
    </code>
  )
}

function Command({ children }: { children: string }) {
  return (
    <pre dir="ltr" className="mt-1 overflow-x-auto rounded-lg bg-primary-900 p-3 font-mono text-xs leading-relaxed text-primary-50">
      {children}
    </pre>
  )
}

/**
 * A translated sentence with its emphasis: `**bold**` becomes <strong>,
 * `` `code` `` becomes <Mono>. The markers are part of the text that is
 * translated, so the Urdu keeps the menu names a person has to find on the
 * device exactly as the device shows them.
 */
function rich(text: string): ReactNode {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/).map((part, index) => {
    if (part.startsWith('**')) return <strong key={index}>{part.slice(2, -2)}</strong>
    if (part.startsWith('`')) return <Mono key={index}>{part.slice(1, -1)}</Mono>
    return part
  })
}

function platforms(tr: Tr): { id: Platform; title: string; body: ReactNode }[] {
  const file = { file: FILE_NAME }
  return [
    {
      id: 'android',
      title: tr('Android phone or tablet'),
      body: (
        <>
          <Steps>
            <li>
              {rich(
                tr(
                  'Tap **Download the certificate** above. Chrome saves `{file}` in **Downloads**. (Tapping the downloaded file does not install it - Android only installs this kind of certificate from Settings.)',
                  file,
                ),
              )}
            </li>
            <li>
              {rich(
                tr(
                  'Open the phone’s **Settings** and search for **CA certificate**. Or go there by hand:',
                ),
              )}
              <ul className="mt-1 list-disc space-y-1 ps-5">
                <li>
                  {rich(
                    tr(
                      'Pixel and most phones: **Security & privacy** > **More security & privacy** > **Encryption & credentials** > **Install a certificate** > **CA certificate**',
                    ),
                  )}
                </li>
                <li>
                  {rich(
                    tr(
                      'Samsung: **Security and privacy** > **More security settings** > **Install from device storage** > **CA certificate**',
                    ),
                  )}
                </li>
              </ul>
            </li>
            <li>
              {rich(
                tr(
                  'Android warns that your data will not be private. Tap **Install anyway** and confirm with your PIN, pattern or fingerprint.',
                ),
              )}
            </li>
            <li>
              {rich(
                tr(
                  'Choose `{file}` from **Downloads**. Android says “CA certificate installed”.',
                  file,
                ),
              )}
            </li>
            <li>
              {tr(
                'Close Chrome completely (swipe it away in the recent-apps view), open it again and reload this page. The check at the top should turn green.',
              )}
            </li>
          </Steps>
          <p className="mt-3 text-sm text-neutral-600">
            {rich(
              tr(
                'To have the app on the home screen: Chrome menu (⋮) > **Add to Home screen** > **Install**.',
              ),
            )}
          </p>
        </>
      ),
    },
    {
      id: 'ios',
      title: tr('iPhone or iPad'),
      body: (
        <>
          <Steps>
            <li>
              {rich(
                tr(
                  'Open this page in **Safari** (not Chrome) and tap **Download the certificate** above. Safari says “This website is trying to download a configuration profile” - tap **Allow**, then **Close**.',
                ),
              )}
            </li>
            <li>
              {rich(
                tr(
                  'Open **Settings**. Tap **Profile Downloaded** near the top (or **General** > **VPN & Device Management**), tap the profile, then **Install**. Enter your passcode and tap **Install** twice more.',
                ),
              )}
            </li>
            <li>
              {rich(
                tr(
                  '**Do not skip this step.** Go to **Settings** > **General** > **About** > **Certificate Trust Settings** (at the very bottom). Under “Enable full trust for root certificates”, switch **on** the entry that starts with “mkcert”, and tap **Continue**. Until this switch is on, the iPhone does not trust the certificate even though it is installed.',
                ),
              )}
            </li>
            <li>
              {tr(
                'Return to Safari and reload this page. The check at the top should turn green.',
              )}
            </li>
            <li>
              {rich(
                tr(
                  'For notifications: tap the **Share** button (the square with an arrow pointing up) > **Add to Home Screen** > **Add**. Open **PIMS Inventory** from the Home Screen, sign in, and tap **Turn on notifications**. An iPhone only allows notifications for web apps that were added to the Home Screen (iOS 16.4 or later).',
                ),
              )}
            </li>
          </Steps>
        </>
      ),
    },
    {
      id: 'windows',
      title: tr('Windows PC'),
      body: (
        <>
          <Steps>
            <li>
              {rich(
                tr(
                  'Click **Download the certificate** above and open the downloaded file `{file}` (if the browser warns about the file type, choose **Keep**). Windows may ask “Do you want to open this file?” - click **Open**.',
                  file,
                ),
              )}
            </li>
            <li>{rich(tr('Click **Install Certificate…**'))}</li>
            <li>
              {rich(
                tr(
                  'Choose **Current User** (or **Local Machine** to cover every user of this PC - needs an administrator) and click **Next**.',
                ),
              )}
            </li>
            <li>
              {rich(
                tr(
                  'Choose **Place all certificates in the following store**, click **Browse…**, pick **Trusted Root Certification Authorities**, then **OK** > **Next** > **Finish**.',
                ),
              )}
            </li>
            <li>
              {rich(
                tr(
                  'Windows shows a security warning with the certificate’s thumbprint. Click **Yes**.',
                ),
              )}
            </li>
            <li>
              {tr(
                'Close every Chrome or Edge window, open the browser again and reload this page. The check at the top should turn green.',
              )}
            </li>
          </Steps>
          <p className="mt-3 text-sm text-neutral-600">
            {rich(
              tr(
                'Firefox keeps its own list: **Settings** > **Privacy & Security** > **Certificates** > **View Certificates…** > **Authorities** > **Import…**, choose the file and tick **Trust this CA to identify websites**.',
              ),
            )}
          </p>
        </>
      ),
    },
    {
      id: 'linux',
      title: tr('Linux PC'),
      body: (
        <>
          <p className="mb-2 text-sm text-neutral-700">
            {tr(
              'Chrome, Chromium and Edge on Linux have their own certificate list. Either way works:',
            )}
          </p>
          <Steps>
            <li>
              {rich(
                tr(
                  'Click **Download the certificate** above; the file `{file}` lands in `~/Downloads`.',
                  file,
                ),
              )}
            </li>
            <li>
              {rich(
                tr(
                  '**In the browser:** open `chrome://certificate-manager` (or **Settings** > **Privacy and security** > **Security** > **Manage certificates**). Under **Custom** > **Installed by you** > **Trusted Certificates** click **Import** and choose the file. Older versions: **Authorities** > **Import**, and tick **Trust this certificate for identifying websites**.',
                ),
              )}
            </li>
            <li>
              {rich(
                tr(
                  '**Or in a terminal** (Debian / Ubuntu; needs the package `libnss3-tools`):',
                ),
              )}
              <Command>
                {`certutil -d sql:$HOME/.pki/nssdb -A -t "C,," -n "PIMS Inventory" -i ~/Downloads/${FILE_NAME}`}
              </Command>
            </li>
            <li>
              {tr(
                'Close every browser window, open the browser again and reload this page. The check at the top should turn green.',
              )}
            </li>
          </Steps>
          <p className="mt-3 text-sm text-neutral-600">
            {rich(
              tr(
                'Firefox: **Settings** > **Privacy & Security** > **View Certificates…** > **Authorities** > **Import…** and tick **Trust this CA to identify websites**. For command-line tools (curl, the mobile app’s build tools), the system store:',
              ),
            )}
          </p>
          <Command>
            {`sudo cp ~/Downloads/${FILE_NAME} /usr/local/share/ca-certificates/${FILE_NAME}\nsudo update-ca-certificates`}
          </Command>
        </>
      ),
    },
  ]
}

const TRUST_TEXT: Record<Trust, { style: string; text: string }> = {
  checking: { style: 'border-neutral-200 bg-white text-neutral-600', text: msg('Checking this device…') },
  trusted: {
    style: 'border-success-200 bg-success-50 text-success-800',
    text: msg('This device trusts the certificate. Nothing more to do here.'),
  },
  untrusted: {
    style: 'border-warning-300 bg-warning-50 text-warning-900',
    text: msg(
      'This device does not trust the certificate yet. Follow the steps for your device below.',
    ),
  },
  unknown: {
    style: 'border-neutral-200 bg-white text-neutral-600',
    text: msg(
      'This browser cannot check by itself. If it shows no warning beside the address, the certificate is trusted.',
    ),
  },
}

/**
 * Public page (no sign-in): gets a phone or PC to trust this server's
 * certificate. Needed once per device when the server runs with its own
 * certificate authority (CERT_MODE=mkcert).
 */
export function SetupPage() {
  const { tr, language, dir } = useTr()
  const [info, setInfo] = useState<CaInfo | null | undefined>(undefined)
  const trust = useTrust()
  const platform = detectPlatform()

  useEffect(() => {
    void staticJson<CaInfo>('/ca/info.json').then(setInfo)
  }, [])

  return (
    <div lang={language} dir={dir} className="min-h-full bg-neutral-100 px-4 py-8">
      <div className="mx-auto max-w-2xl">
        <div className="mb-4 flex justify-end">
          <LanguageToggle language={language} label={tr('Language')} compact />
        </div>
        <div className="mb-6 flex items-center gap-4">
          <PimsLogo className="size-14 shadow-sm" />
          <div>
            <h1 className="text-xl font-semibold text-primary-800">{tr('Set up this device')}</h1>
            <p className="text-sm text-neutral-600">{tr('PIMS Inventory · secure connection')}</p>
          </div>
        </div>

        {info === undefined && <p className="text-sm text-neutral-600">{tr('Loading…')}</p>}

        {info === null && (
          <div className="rounded-xl border border-neutral-200 bg-white p-5 text-sm text-neutral-700">
            <p>
              {tr(
                'This server uses a certificate that phones and computers already trust. There is nothing to install on this device.',
              )}
            </p>
            <p className="mt-2 text-neutral-600">
              {tr(
                'If your browser still shows a warning, check that the address is typed exactly as your administrator gave it, and that the device’s date and time are right.',
              )}
            </p>
          </div>
        )}

        {info && (
          <div className="space-y-5">
            <p
              role="status"
              className={`rounded-xl border px-4 py-3 text-sm font-medium ${TRUST_TEXT[trust].style}`}
            >
              {tr(TRUST_TEXT[trust].text)}
            </p>

            <section className="rounded-xl border border-neutral-200 bg-white p-5 text-sm text-neutral-700">
              <h2 className="text-base font-semibold text-neutral-900">{tr('Why this is needed')}</h2>
              <p className="mt-2">
                {rich(
                  tr(
                    'PIMS Inventory runs on a server inside the hospital. The connection to it is encrypted with a certificate the hospital issued itself, so each phone and computer has to be told **once** to trust it.',
                  ),
                )}
              </p>
              <p className="mt-2 rounded-lg bg-warning-50 px-3 py-2 text-warning-900">
                {rich(
                  tr(
                    '**Tapping “Advanced” and “Proceed anyway” is not enough.** The pages will open, but the browser refuses to start the app’s background service on a site with a certificate error - so the app cannot be installed and **notifications cannot be turned on** until the certificate is trusted on this device.',
                  ),
                )}
              </p>

              {/* A plain link, not a script download: Safari on an iPhone only
                  offers to install the profile when it navigates to the file. */}
              <a
                href={CA_FILE}
                className="mt-4 inline-flex items-center gap-2 rounded-lg bg-primary-800 px-4 py-2.5 text-sm font-medium text-white hover:bg-primary-900"
              >
                <DownloadIcon />
                {tr('Download the certificate')}
              </a>
              <dl className="mt-4 space-y-2 text-xs text-neutral-600">
                <div>
                  <dt className="font-medium text-neutral-700">{tr('Name shown while installing')}</dt>
                  <dd>
                    <span dir="ltr">{info.ca_name}</span>{' '}
                    <span className="text-neutral-500">(mkcert development CA)</span>
                  </dd>
                </div>
                <div>
                  <dt className="font-medium text-neutral-700">
                    {tr('Fingerprint (SHA-256) - should match what your device shows')}
                  </dt>
                  <dd className="font-mono break-all" dir="ltr">
                    {info.ca_fingerprint_sha256}
                  </dd>
                </div>
                <div>
                  <dt className="font-medium text-neutral-700">{tr('Addresses it covers')}</dt>
                  <dd className="font-mono break-all" dir="ltr">
                    {info.names.join(', ')}
                  </dd>
                </div>
              </dl>
              <p className="mt-3 text-xs text-neutral-500">
                {tr(
                  'The file is the public half of the certificate and is safe to share. Only install it on devices used for hospital work.',
                )}
              </p>
            </section>

            <section>
              <h2 className="mb-2 text-base font-semibold text-neutral-900">
                {tr('Install it on your device')}
              </h2>
              <div className="space-y-2">
                {platforms(tr).map((entry) => (
                  <details
                    key={entry.id}
                    open={entry.id === platform}
                    className="group rounded-xl border border-neutral-200 bg-white open:shadow-sm"
                  >
                    <summary className="flex cursor-pointer items-center justify-between gap-3 px-5 py-3.5 text-sm font-medium text-neutral-900">
                      <span>
                        {entry.title}
                        {entry.id === platform && (
                          <span className="ms-2 rounded-full bg-secondary-50 px-2 py-0.5 text-xs font-medium text-secondary-700">
                            {tr('This device')}
                          </span>
                        )}
                      </span>
                      <span className="text-neutral-400 group-open:rotate-180" aria-hidden="true">
                        ▾
                      </span>
                    </summary>
                    <div className="border-t border-neutral-100 px-5 py-4">{entry.body}</div>
                  </details>
                ))}
              </div>
            </section>
          </div>
        )}

        <p className="mt-6 text-center text-sm">
          <Link to="/login" className="font-medium text-primary-600 hover:underline">
            {tr('Go to sign-in')}
          </Link>
        </p>
        <PoweredBy className="mt-6" />
      </div>
    </div>
  )
}
