// Product name and identity in one place. To rename the app, change this file
// (plus manifest.webmanifest, index.html <title> and the Python constant ownband.APP_NAME).
export const BRAND = {
  name: 'OwnBand',
  coach: 'OwnBand Coach',
  key: 'ownband',            // localStorage prefix and cache name
};
export const storeKey = (k) => `${BRAND.key}.${k}`;
