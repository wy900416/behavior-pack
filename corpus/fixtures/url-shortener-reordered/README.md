# url-shortener-reordered

The same records as `../url-shortener/specs/system/url-shortener.slf`, with the
two `req` records swapped. `hash` must return the same digest for both files;
trace `TR-0025` pins that order-independent behavior (pack `specd/cli@5`).
