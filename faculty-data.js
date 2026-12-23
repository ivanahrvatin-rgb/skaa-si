/* SKAA faculty – one object per speaker. Used by faculty.html (the grid, split into the two teams) and speaker.html (each speaker's own subpage).
   name    – full name
   team    – 'ortho' (Orthopaedics team) or 'physio' (Rehabilitation team)
   captain – true for the team captain (shown first in the team)
   role    – line under the name (currently the role in the SKAA 2027 programme; replace with profession · institution, country)
   photo   – path to an image (e.g. assets/faculty/name.jpg) or '' to show initials
   cv      – short CV (5–8 sentences); a blank line in the text starts a new paragraph
   slug    – optional: the subpage address is speaker.html#slug; when omitted it is made from the name */
window.SKAA_FACULTY = [
  {name:"Benjamin Marjanovič", team:"ortho", captain:true, role:"Team captain · Expert jury", photo:"assets/faculty/benjamin-marjanovic.jpg", cv:"Biography to follow."},
  {name:"Bogdan Ambrožič", team:"ortho", role:"Speaker · Expert jury", photo:"assets/faculty/bogdan-ambrozic.jpg", cv:"Biography to follow."},
  {name:"Emmanouil Antonogiannakis", team:"ortho", role:"Battle · Speaker", photo:"assets/faculty/emmanouil-antonogiannakis.jpg", cv:"Biography to follow."},
  {name:"Markas Fiodorovas", team:"ortho", role:"Battle · Speaker · Expert jury", photo:"assets/faculty/markas-fiodorovas.jpg", cv:"Biography to follow."},
  {name:"Boštjan Gosnik", team:"ortho", role:"Speaker · Expert jury", photo:"assets/faculty/bostjan-gosnik.jpg", cv:"Biography to follow."},
  {name:"Neil Jain", team:"ortho", role:"Battle · Speaker · Expert jury", photo:"assets/faculty/neil-jain.jpg", cv:"Biography to follow."},
  {name:"Simon Kovač", team:"ortho", role:"Battle · Speaker", photo:"", cv:"Biography and photo to follow."},
  {name:"Ladislav Kovačič", team:"ortho", role:"Battle · Speaker · Expert jury", photo:"assets/faculty/ladislav-kovacic.jpg", cv:"Biography to follow."},
  {name:"Guido Marra", team:"ortho", role:"Battle · Speaker · Expert jury", photo:"assets/faculty/guido-marra.jpg", cv:"Biography to follow."},
  {name:"David Martinčič", team:"ortho", role:"Speaker · Expert jury", photo:"assets/faculty/david-martincic.jpg", cv:"Biography to follow."},
  {name:"Àngel Masferrer", team:"ortho", role:"Battle · Speaker · Expert jury", photo:"assets/faculty/angel-masferrer.jpg", cv:"Biography to follow."},
  {name:"Jakob Merkač", team:"ortho", role:"Speaker · Expert jury", photo:"assets/faculty/jakob-merkac.jpg", cv:"Biography to follow."},
  {name:"Nino Mirnik", team:"ortho", role:"Expert jury", photo:"assets/faculty/nino-mirnik.jpg", cv:"Biography to follow."},
  {name:"Marko Nabergoj", team:"ortho", role:"Speaker · Expert jury", photo:"assets/faculty/marko-nabergoj.jpg", cv:"Biography to follow."},
  {name:"Samo Novak", team:"ortho", role:"Speaker · Expert jury", photo:"assets/faculty/samo-novak.jpg", cv:"Biography to follow."},
  {name:"Boris Poberaj", team:"ortho", role:"Speaker · Expert jury", photo:"assets/faculty/boris-poberaj.jpg", cv:"Biography to follow."},
  {name:"Giuseppe Porcellini", team:"ortho", role:"Battle · Speaker · Expert jury", photo:"assets/faculty/giuseppe-porcellini.jpg", cv:"Biography to follow."},
  {name:"Ivana Hrvatin", team:"physio", captain:true, role:"Physiotherapist, MSc · Valdoltra Orthopaedic Hospital, Slovenia", photo:"assets/faculty/ivana-hrvatin.jpg", cv:"Ivana Hrvatin graduated in March 2017 from the Faculty of Health Sciences, University of Ljubljana, and after graduation began working as a physiotherapist at the Gynaecological Clinic of the University Medical Centre Ljubljana. In the same year she enrolled in the master’s programme in physiotherapy at the Faculty of Health Sciences, University of Ljubljana, earning her Master’s degree in April 2021.\n\nSince July 2020 she has been employed at the Valdoltra Orthopaedic Hospital, where her clinical work focuses on musculoskeletal rehabilitation – particularly shoulder and knee joint function, muscle inhibition and pain management. Her research is primarily focused on shoulder and knee rehabilitation. She has co-authored several systematic reviews and research articles on topics including scapular stabilisation in subacromial syndrome, the effectiveness of graded activity for chronic low back pain, and the measurement properties of pain assessment tools.\n\nShe is also active in academic teaching: she is a lecturer at the Faculty of Health Sciences, University of Ljubljana, and has previously worked at the Faculty of Health Sciences, University of Primorska."},
  {name:"Matej Bombač", team:"physio", role:"Expert jury", photo:"", cv:"Biography and photo to follow."},
  {name:"Amy Bowzaylo", team:"physio", role:"Battle · Expert jury", photo:"assets/faculty/amy-bowzaylo.jpg", cv:"Biography and photo to follow."},
  {name:"Fabrizio Brindisino", team:"physio", role:"Physiotherapist, OMPT, PhD · University of Molise, Italy", photo:"assets/faculty/fabrizio-brindisino.jpg", cv:"Fabrizio Brindisino, PT, OMPT, PhD, is Adjunct Professor at the Department of Medicine and Health Sciences “Vincenzo Tiberio”, University of Molise, Campobasso, Italy. He graduated with honours (110/110 cum laude) from the University of Bari in November 2005 and immediately began his clinical career in Lecce at one of the largest centres of prosthetic implantology, focusing on pre- and post-surgical rehabilitation. Over the years he has attended and lectured at numerous training courses, congresses and seminars on surgical procedures and on the evaluation and management of sequelae of orthopaedic and trauma surgery of the upper and lower limbs – the core of his private practice at FTM Private Practice in Lizzanello (Lecce).\n\nRecognising advanced training in manual therapy and musculoskeletal disorders as essential and complementary to his clinical work, he completed a Master’s degree in Manual Therapy at the University of Padua in 2012. In 2015 he was appointed lecturer at the University of Rome Tor Vergata in the Master’s programme in Manual Therapy Applied to Physiotherapy, where he teaches Manual Therapy Applied to the Shoulder Complex. In 2019 he became Adjunct Professor at the University of Molise in the Master’s programme in Science and Practice in Musculoskeletal Physiotherapy, and in the same year he completed the two-year programme at the University of Florence, earning a Master of Science in Rehabilitation Sciences of the Health Professions. In July 2026 he obtained his PhD in Technologies and Innovation in Medicine from the University of Molise, where he currently serves as Adjunct Professor in the Bachelor’s Degree Programme in Physiotherapy.\n\nHis professional development in the evaluation and management of musculoskeletal disorders continues to expand alongside his academic activity and his teaching in continuing education courses for physiotherapists. He is the author and co-author of numerous scientific publications in indexed journals, a member of the Rehabilitation and the Guidelines and Registries committees of the Italian Society of Shoulder and Elbow Surgery (SICSeG), and Handling Editor of BMC Sports Science, Medicine and Rehabilitation."},
  {name:"Leopoldo Buttinioni", team:"physio", role:"Battle · Expert jury", photo:"", cv:"Biography and photo to follow."},
  {name:"Katarina Cunder", team:"physio", role:"Speaker · Expert jury", photo:"", cv:"Biography and photo to follow."},
  {name:"Sean Gibbons", team:"physio", role:"Battle · Expert jury", photo:"", cv:"Biography and photo to follow."},
  {name:"Klemen Grabljevec", team:"physio", role:"Battle", photo:"", cv:"Biography and photo to follow."},
  {name:"Lana Jović", team:"physio", role:"Expert jury", photo:"", cv:"Biography and photo to follow."},
  {name:"Julija Kralj", team:"physio", role:"Physiotherapist · Valdoltra Orthopaedic Hospital, Slovenia", photo:"assets/faculty/julija-kralj.jpg", cv:"Julija Kralj graduated in 2023 from the Faculty of Health Sciences, University of Primorska. During her studies she completed an Erasmus traineeship at the Physiko- und Rheumatherapie – Institut für Physikalische Medizin in St. Pölten, Austria.\n\nAfter graduation she began working as an intern at the Valdoltra Orthopaedic Hospital, where she has since been employed as a physiotherapist. Her work focuses on musculoskeletal rehabilitation, particularly of the shoulder and knee joints, as well as the treatment of idiopathic scoliosis in paediatric patients.\n\nIn 2023 she enrolled in the master’s programme at the Faculty of Health Sciences, University of Primorska, where she is currently studying."},
  {name:"Neža Majdič", team:"physio", role:"Speaker · Expert jury", photo:"", cv:"Biography and photo to follow."},
  {name:"Robbie Ohashi", team:"physio", role:"Battle · Expert jury", photo:"", cv:"Biography and photo to follow."},
  {name:"Maria Papatzikou", team:"physio", role:"Physiotherapist · Dr Manos Brilakis Orthopaedic Clinic, Greece", photo:"assets/faculty/maria-papatzikou.jpg", cv:"Maria Papatzikou is a physiotherapist based in Greece. She earned her degree in physiotherapy from the School of Health Professions at the Technological and Professional Institute of Athens.\n\nShe has specialised training in Neurodevelopmental Treatment, with expertise in movement observation, analysis and retraining.\n\nFor the past eight years she has collaborated exclusively with Dr Manos Brilakis’s Orthopaedic Clinic, where she leads the rehabilitation programmes for post-operative patients, ensuring optimal recovery outcomes through evidence-based practice."},
  {name:"Andrea Piccozzi", team:"physio", role:"Battle · Speaker · Expert jury", photo:"", cv:"Biography and photo to follow."},
  {name:"Robert Prill", team:"physio", role:"Battle", photo:"", cv:"Biography and photo to follow."},
  {name:"Marina Rojc", team:"physio", role:"Expert jury", photo:"", cv:"Biography and photo to follow."},
  {name:"Špela Škerjanc", team:"physio", role:"Expert jury", photo:"", cv:"Biography and photo to follow."},
  {name:"Renata Vauhnik", team:"physio", role:"Associate Professor of Physiotherapy, PhD · University of Ljubljana, Slovenia", photo:"assets/faculty/renata-vauhnik.jpg", cv:"Renata Vauhnik, PhD, is Associate Professor of Physiotherapy at the Department of Physiotherapy, Faculty of Health Sciences, University of Ljubljana.\n\nShe graduated in physiotherapy from the University of Ljubljana in 1998, obtained her MSc in Physiotherapy from the University of East London in 1999 and her PhD in Physiotherapy from King’s College London in 2010."},
  {name:"Matej Voglar", team:"physio", role:"Physiotherapist, PhD · Faculty of Health Sciences, University of Primorska, Slovenia", photo:"assets/faculty/matej-voglar.jpg", cv:"Matej Voglar, PhD, Assistant Professor, holds a master’s degree in kinesiology and a bachelor’s degree in physiotherapy. He is Head of the Department of Physiotherapy and a lecturer at the Faculty of Health Sciences, University of Primorska.\n\nHis research focuses on the mechanisms underlying low back pain and on the effects of manual techniques. He holds an international licence in manual therapy and orthopaedic medicine from the Orthopaedic Medicine association, has completed training in the Maitland concept and numerous other courses in the management of musculoskeletal disorders."}
];

/* Helpers shared by both pages (no need to edit). */
window.SKAA_FACULTY_UTIL = (function(){
  function slugify(s){
    return String(s).normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'') || 'speaker';
  }
  var seen = {};
  window.SKAA_FACULTY.forEach(function(p){
    var base = p.slug ? slugify(p.slug) : slugify(p.name), s = base, n = 2;
    while (seen[s]) { s = base + '-' + n++; }
    seen[s] = true; p.slug = s;
  });
  function initials(n){ return String(n).split(/\s+/).map(function(w){ return w[0] || ''; }).join('').slice(0,2).toUpperCase(); }
  function photoHtml(p){
    if (p.photo) { var i = document.createElement('img'); i.src = p.photo; i.alt = ''; return i.outerHTML; }
    return initials(p.name).replace(/[&<>]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;'}[c]; });
  }
  function find(slug){ for (var i = 0; i < window.SKAA_FACULTY.length; i++) { if (window.SKAA_FACULTY[i].slug === slug) return i; } return -1; }
  var TEAMS = [{key:'ortho', label:'Orthopaedics team'}, {key:'physio', label:'Rehabilitation team'}];
  function teamLabel(key){ for (var i = 0; i < TEAMS.length; i++) { if (TEAMS[i].key === key) return TEAMS[i].label; } return ''; }
  /* The two teams in display order; within a team the captain comes first, then the order of the list above. */
  function teams(){
    return TEAMS.map(function(t){
      var people = window.SKAA_FACULTY.filter(function(p){ return p.team === t.key; });
      people.sort(function(a, b){ return (b.captain ? 1 : 0) - (a.captain ? 1 : 0); });
      return { key: t.key, label: t.label, people: people };
    }).filter(function(t){ return t.people.length; });
  }
  return { initials: initials, photoHtml: photoHtml, find: find, teams: teams, teamLabel: teamLabel };
})();
