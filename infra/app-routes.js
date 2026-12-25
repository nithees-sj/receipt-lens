// CloudFront Function (cloudfront-js-2.0), on viewer requests to the website.
// App routes such as /bills/01J... have no file extension: they get index.html, and the
// app's router takes it from there. Files (/assets/x.js, /samples/y.jpg) pass through.
function handler(event) {
  var request = event.request;
  var uri = request.uri;
  var lastSlash = uri.lastIndexOf('/');
  var lastDot = uri.lastIndexOf('.');
  if (lastDot <= lastSlash) {
    request.uri = '/index.html';
  }
  return request;
}
