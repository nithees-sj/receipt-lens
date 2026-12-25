import page from './Page.module.css';

export function Privacy() {
  return (
    <div className={`${page.page} ${page.narrow}`}>
      <article className={page.prose}>
        <h1>Privacy</h1>
        <p className={page.lead}>
          Receipt Lens keeps as little as it can, for as short a time as it can.
        </p>
        <h2>What is stored</h2>
        <ul>
          <li>
            Each photo you add, after your browser has shrunk it and removed its location data.
          </li>
          <li>What was read from each bill, and any corrections you make.</li>
          <li>
            For members, your email address and a password managed by Amazon Cognito. We never see
            your password.
          </li>
          <li>Counts of reads per day, used for the daily limits.</li>
        </ul>
        <h2>For how long</h2>
        <ul>
          <li>Guest sessions, with their bills and photos, are deleted after 24 hours.</li>
          <li>Member bills and photos are kept until you delete them or your account.</li>
          <li>Deleting your account removes every bill, photo and your sign-in straight away.</li>
          <li>
            System logs are kept for 14 days and never contain bill contents, email addresses or
            sign-in tokens.
          </li>
        </ul>
        <h2>Who reads your photos</h2>
        <p>
          The app runs in Amazon Web Services in Mumbai. To read a bill, the photo is sent to Amazon
          Bedrock. Bedrock may answer the request from an AWS Region outside India, so your photo
          may be processed outside India. Bedrock does not use your photos to improve its models and
          does not share them with model providers (see the{' '}
          <a href="https://aws.amazon.com/bedrock/faqs/">Amazon Bedrock FAQs</a>).
        </p>
        <h2>What is not collected</h2>
        <p>There are no trackers, no analytics, no adverts and no third-party scripts.</p>
      </article>
    </div>
  );
}
