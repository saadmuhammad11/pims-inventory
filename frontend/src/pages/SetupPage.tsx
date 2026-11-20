import { type ReactNode, useEffect, useState } from 'react'
import { Link } from 'react-router'

import { DownloadIcon } from '@/components/icons'
import { PimsLogo } from '@/components/PimsLogo'
import { PoweredBy } from '@/components/PoweredBy'
import { staticJson } from '@/lib/api/client'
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
  return <ol className="list-decimal space-y-2 pl-5 text-sm text-neutral-700">{children}</ol>
}

function Mono({ children }: { children: ReactNode }) {
  return (
    <code className="rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-[0.8rem] break-all text-neutral-800">
      {children}
    </code>
  )
}

function Command({ children }: { children: string }) {
  return (
    <pre className="mt-1 overflow-x-auto rounded-lg bg-primary-900 p-3 font-mono text-xs leading-relaxed text-primary-50">
      {children}
    </pre>
  )
}

const PLATFORMS: { id: Platform; title: string; body: ReactNode }[] = [
  {
    id: 'android',
    title: 'Android phone or tablet',
    body: (
      <>
        <Steps>
          <li>
            Tap <strong>Download the certificate</strong> above. Chrome saves{' '}
            <Mono>{FILE_NAME}</Mono> in <strong>Downloads</strong>. (Tapping the downloaded file
            does not install it - Android only installs this kind of certificate from Settings.)
          </li>
          <li>
            Open the phone’s <strong>Settings</strong> and search for{' '}
            <strong>CA certificate</strong>. Or go there by hand:
            <ul className="mt-1 list-disc space-y-1 pl-5">
              <li>
                Pixel and most phones: <strong>Security &amp; privacy</strong> &gt;{' '}
                <strong>More security &amp; privacy</strong> &gt;{' '}
                <strong>Encryption &amp; credentials</strong> &gt;{' '}
                <strong>Install a certificate</strong> &gt; <strong>CA certificate</strong>
              </li>
              <li>
                Samsung: <strong>Security and privacy</strong> &gt;{' '}
                <strong>More security settings</strong> &gt;{' '}
                <strong>Install from device storage</strong> &gt; <strong>CA certificate</strong>
              </li>
            </ul>
          </li>
          <li>
            Android warns that your data will not be private. Tap <strong>Install anyway</strong>{' '}
            and confirm with your PIN, pattern or fingerprint.
          </li>
          <li>
            Choose <Mono>{FILE_NAME}</Mono> from <strong>Downloads</strong>. Android says “CA
            certificate installed”.
          </li>
          <li>
            Close Chrome completely (swipe it away in the recent-apps view), open it again and
            reload this page. The check at the top should turn green.
          </li>
        </Steps>
        <p className="mt-3 text-sm text-neutral-600">
          To have the app on the home screen: Chrome menu (⋮) &gt;{' '}
          <strong>Add to Home screen</strong> &gt; <strong>Install</strong>.
        </p>
      </>
    ),
  },
  {
    id: 'ios',
    title: 'iPhone or iPad',
    body: (
      <>
        <Steps>
          <li>
            Open this page in <strong>Safari</strong> (not Chrome) and tap{' '}
            <strong>Download the certificate</strong> above. Safari says “This website is trying to
            download a configuration profile” - tap <strong>Allow</strong>, then{' '}
            <strong>Close</strong>.
          </li>
          <li>
            Open <strong>Settings</strong>. Tap <strong>Profile Downloaded</strong> near the top (or{' '}
            <strong>General</strong> &gt; <strong>VPN &amp; Device Management</strong>), tap the
            profile, then <strong>Install</strong>. Enter your passcode and tap{' '}
            <strong>Install</strong> twice more.
          </li>
          <li>
            <strong>Do not skip this step.</strong> Go to <strong>Settings</strong> &gt;{' '}
            <strong>General</strong> &gt; <strong>About</strong> &gt;{' '}
            <strong>Certificate Trust Settings</strong> (at the very bottom). Under “Enable full
            trust for root certificates”, switch <strong>on</strong> the entry that starts with
            “mkcert”, and tap <strong>Continue</strong>. Until this switch is on, the iPhone does
            not trust the certificate even though it is installed.
          </li>
          <li>Return to Safari and reload this page. The check at the top should turn green.</li>
          <li>
            For notifications: tap the <strong>Share</strong> button (the square with an arrow
            pointing up) &gt; <strong>Add to Home Screen</strong> &gt; <strong>Add</strong>. Open{' '}
            <strong>PIMS Inventory</strong> from the Home Screen, sign in, and tap{' '}
            <strong>Turn on notifications</strong>. An iPhone only allows notifications for web
            apps that were added to the Home Screen (iOS 16.4 or later).
          </li>
        </Steps>
      </>
    ),
  },
  {
    id: 'windows',
    title: 'Windows PC',
    body: (
      <>
        <Steps>
          <li>
            Click <strong>Download the certificate</strong> above and open the downloaded file{' '}
            <Mono>{FILE_NAME}</Mono> (if the browser warns about the file type, choose{' '}
            <strong>Keep</strong>). Windows may ask “Do you want to open this file?” - click{' '}
            <strong>Open</strong>.
          </li>
          <li>
            Click <strong>Install Certificate…</strong>
          </li>
          <li>
            Choose <strong>Current User</strong> (or <strong>Local Machine</strong> to cover every
            user of this PC - needs an administrator) and click <strong>Next</strong>.
          </li>
          <li>
            Choose <strong>Place all certificates in the following store</strong>, click{' '}
            <strong>Browse…</strong>, pick <strong>Trusted Root Certification Authorities</strong>,
            then <strong>OK</strong> &gt; <strong>Next</strong> &gt; <strong>Finish</strong>.
          </li>
          <li>
            Windows shows a security warning with the certificate’s thumbprint. Click{' '}
            <strong>Yes</strong>.
          </li>
          <li>
            Close every Chrome or Edge window, open the browser again and reload this page. The
            check at the top should turn green.
          </li>
        </Steps>
        <p className="mt-3 text-sm text-neutral-600">
          Firefox keeps its own list: <strong>Settings</strong> &gt;{' '}
          <strong>Privacy &amp; Security</strong> &gt; <strong>Certificates</strong> &gt;{' '}
          <strong>View Certificates…</strong> &gt; <strong>Authorities</strong> &gt;{' '}
          <strong>Import…</strong>, choose the file and tick{' '}
          <strong>Trust this CA to identify websites</strong>.
        </p>
      </>
    ),
  },
  {
    id: 'linux',
    title: 'Linux PC',
    body: (
      <>
        <p className="mb-2 text-sm text-neutral-700">
          Chrome, Chromium and Edge on Linux have their own certificate list. Either way works:
        </p>
        <Steps>
          <li>
            Click <strong>Download the certificate</strong> above; the file{' '}
            <Mono>{FILE_NAME}</Mono> lands in <Mono>~/Downloads</Mono>.
          </li>
          <li>
            <strong>In the browser:</strong> open <Mono>chrome://certificate-manager</Mono> (or{' '}
            <strong>Settings</strong> &gt; <strong>Privacy and security</strong> &gt;{' '}
            <strong>Security</strong> &gt; <strong>Manage certificates</strong>). Under{' '}
            <strong>Custom</strong> &gt; <strong>Installed by you</strong> &gt;{' '}
            <strong>Trusted Certificates</strong> click <strong>Import</strong> and choose the file.
            Older versions: <strong>Authorities</strong> &gt; <strong>Import</strong>, and tick{' '}
            <strong>Trust this certificate for identifying websites</strong>.
          </li>
          <li>
            <strong>Or in a terminal</strong> (Debian / Ubuntu; needs the package{' '}
            <Mono>libnss3-tools</Mono>):
            <Command>
              {`certutil -d sql:$HOME/.pki/nssdb -A -t "C,," -n "PIMS Inventory" -i ~/Downloads/${FILE_NAME}`}
            </Command>
          </li>
          <li>
            Close every browser window, open the browser again and reload this page. The check at
            the top should turn green.
          </li>
        </Steps>
        <p className="mt-3 text-sm text-neutral-600">
          Firefox: <strong>Settings</strong> &gt; <strong>Privacy &amp; Security</strong> &gt;{' '}
          <strong>View Certificates…</strong> &gt; <strong>Authorities</strong> &gt;{' '}
          <strong>Import…</strong> and tick <strong>Trust this CA to identify websites</strong>.
          For command-line tools (curl, the mobile app’s build tools), the system store:
        </p>
        <Command>
          {`sudo cp ~/Downloads/${FILE_NAME} /usr/local/share/ca-certificates/${FILE_NAME}\nsudo update-ca-certificates`}
        </Command>
      </>
    ),
  },
]

const TRUST_TEXT: Record<Trust, { style: string; text: string }> = {
  checking: { style: 'border-neutral-200 bg-white text-neutral-600', text: 'Checking this device…' },
  trusted: {
    style: 'border-success-200 bg-success-50 text-success-800',
    text: 'This device trusts the certificate. Nothing more to do here.',
  },
  untrusted: {
    style: 'border-warning-300 bg-warning-50 text-warning-900',
    text: 'This device does not trust the certificate yet. Follow the steps for your device below.',
  },
  unknown: {
    style: 'border-neutral-200 bg-white text-neutral-600',
    text: 'This browser cannot check by itself. If it shows no warning beside the address, the certificate is trusted.',
  },
}

/**
 * Public page (no sign-in): gets a phone or PC to trust this server's
 * certificate. Needed once per device when the server runs with its own
 * certificate authority (CERT_MODE=mkcert).
 */
export function SetupPage() {
  const [info, setInfo] = useState<CaInfo | null | undefined>(undefined)
  const trust = useTrust()
  const platform = detectPlatform()

  useEffect(() => {
    void staticJson<CaInfo>('/ca/info.json').then(setInfo)
  }, [])

  return (
    <div className="min-h-full bg-neutral-100 px-4 py-8">
      <div className="mx-auto max-w-2xl">
        <div className="mb-6 flex items-center gap-4">
          <PimsLogo className="size-14 shadow-sm" />
          <div>
            <h1 className="text-xl font-semibold text-primary-800">Set up this device</h1>
            <p className="text-sm text-neutral-600">PIMS Inventory · secure connection</p>
          </div>
        </div>

        {info === undefined && <p className="text-sm text-neutral-600">Loading…</p>}

        {info === null && (
          <div className="rounded-xl border border-neutral-200 bg-white p-5 text-sm text-neutral-700">
            <p>
              This server uses a certificate that phones and computers already trust. There is
              nothing to install on this device.
            </p>
            <p className="mt-2 text-neutral-600">
              If your browser still shows a warning, check that the address is typed exactly as
              your administrator gave it, and that the device’s date and time are right.
            </p>
          </div>
        )}

        {info && (
          <div className="space-y-5">
            <p
              role="status"
              className={`rounded-xl border px-4 py-3 text-sm font-medium ${TRUST_TEXT[trust].style}`}
            >
              {TRUST_TEXT[trust].text}
            </p>

            <section className="rounded-xl border border-neutral-200 bg-white p-5 text-sm text-neutral-700">
              <h2 className="text-base font-semibold text-neutral-900">Why this is needed</h2>
              <p className="mt-2">
                PIMS Inventory runs on a server inside the hospital. The connection to it is
                encrypted with a certificate the hospital issued itself, so each phone and computer
                has to be told <strong>once</strong> to trust it.
              </p>
              <p className="mt-2 rounded-lg bg-warning-50 px-3 py-2 text-warning-900">
                <strong>Tapping “Advanced” and “Proceed anyway” is not enough.</strong> The pages
                will open, but the browser refuses to start the app’s background service on a site
                with a certificate error - so the app cannot be installed and{' '}
                <strong>notifications cannot be turned on</strong> until the certificate is trusted
                on this device.
              </p>

              {/* A plain link, not a script download: Safari on an iPhone only
                  offers to install the profile when it navigates to the file. */}
              <a
                href={CA_FILE}
                className="mt-4 inline-flex items-center gap-2 rounded-lg bg-primary-800 px-4 py-2.5 text-sm font-medium text-white hover:bg-primary-900"
              >
                <DownloadIcon />
                Download the certificate
              </a>
              <dl className="mt-4 space-y-2 text-xs text-neutral-600">
                <div>
                  <dt className="font-medium text-neutral-700">Name shown while installing</dt>
                  <dd>
                    {info.ca_name} <span className="text-neutral-500">(mkcert development CA)</span>
                  </dd>
                </div>
                <div>
                  <dt className="font-medium text-neutral-700">
                    Fingerprint (SHA-256) - should match what your device shows
                  </dt>
                  <dd className="font-mono break-all">{info.ca_fingerprint_sha256}</dd>
                </div>
                <div>
                  <dt className="font-medium text-neutral-700">Addresses it covers</dt>
                  <dd className="font-mono break-all">{info.names.join(', ')}</dd>
                </div>
              </dl>
              <p className="mt-3 text-xs text-neutral-500">
                The file is the public half of the certificate and is safe to share. Only install
                it on devices used for hospital work.
              </p>
            </section>

            <section>
              <h2 className="mb-2 text-base font-semibold text-neutral-900">
                Install it on your device
              </h2>
              <div className="space-y-2">
                {PLATFORMS.map((entry) => (
                  <details
                    key={entry.id}
                    open={entry.id === platform}
                    className="group rounded-xl border border-neutral-200 bg-white open:shadow-sm"
                  >
                    <summary className="flex cursor-pointer items-center justify-between gap-3 px-5 py-3.5 text-sm font-medium text-neutral-900">
                      <span>
                        {entry.title}
                        {entry.id === platform && (
                          <span className="ml-2 rounded-full bg-secondary-50 px-2 py-0.5 text-xs font-medium text-secondary-700">
                            This device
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
            Go to sign-in
          </Link>
        </p>
        <PoweredBy className="mt-6" />
      </div>
    </div>
  )
}
