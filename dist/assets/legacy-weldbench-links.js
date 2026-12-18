// Keep earlier bookmarks to the comparison and methodology working.
if (location.hash === '#compare' || location.hash === '#methods') {
  location.replace('/weldbench/agents/' + location.hash);
}
