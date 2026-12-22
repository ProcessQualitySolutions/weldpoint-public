// Keep earlier bookmarks to the comparison and methodology working.
if (location.hash === '#compare' || location.hash === '#methods') {
  location.replace('/benchmarks/weldbench-agents/' + location.hash);
} else {
  location.replace('/benchmarks/');
}
