const csrftoken = getCookie('csrftoken');
document.addEventListener("DOMContentLoaded", main);

function main(){
    ovatos_esemenykapcsolas('#kituz', 'click', create_kituzes);
    ovatos_esemenykapcsolas('#szervezeti-kituz', 'click', create_szervezeti_kituzes);
    ovatos_esemenykapcsolas('#tema', 'change', frissites_feladat);
    ovatos_esemenykapcsolas("#temaadd", 'click', create_temakor);
    ovatos_esemenykapcsolas("#feladatadd", 'click', create_feladat);

}

//////////////////////////////////////
// DOM-kezelés

async function frissites_feladat(){
    let a_feladat_select = document.querySelector('#feladat');
    a_feladat_select.innerHTML = "<option selected disabled hidden>Válassz feladatot!</option>";
    
    let a_tema_select = document.querySelector('#tema');
    let a_feladatok = await read_tema_feladatai(a_tema_select.value);
    for (const a_feladat of a_feladatok) {
        let option = document.createElement('option');
        option.innerHTML = a_feladat.nev;
        option.value = a_feladat.id;
        a_feladat_select.appendChild(option);
    }
}


//////////////////////////////////////
// TEMA API

// READ
async function read_tema_feladatai(temaid){
    let url = `${window.location.origin}/${hazioldalurl()}/api/get/feladat/read/tema/${temaid}/`;
    return await olvaso_fetch(url);
}



//////////////////////////////////////
// KITUZES API

// CREATE
async function create_kituzes(){
    let url = `${window.location.origin}/${hazioldalurl()}/api/post/kituzes/create/`;
    let szotar = {
        'temaid':document.querySelector('#tema').value,
        'feladatid':document.querySelector('#feladat').value,
        'csoportid':document.querySelector('#csoport').value,
        'hatarido':document.querySelector('#hatarido').value,
    };
    let res = await kuldo_fetch(url, szotar);
    alert(res);
}

async function create_szervezeti_kituzes(){
    const gombok = [document.querySelector('#kituz'), document.querySelector('#szervezeti-kituz')];
    const allapot = document.querySelector('#szervezeti-allapot');
    const naplo = document.querySelector('#szervezeti-naplo');
    if (!confirm('A kitűzés privát GitHub-repókat és hozzáféréseket hoz létre. Folytatod?')) return;
    gombok.forEach(gomb => gomb.disabled = true);
    naplo.value = '';
    function naplozas(uzenet, hiba = false) {
        naplo.value += (naplo.value ? '\n\n' : '') + uzenet;
        naplo.scrollTop = naplo.scrollHeight;
        if (hiba) console.error(uzenet);
        else console.log(uzenet);
    }
    const adatok = {
        feladatid: document.querySelector('#feladat').value,
        csoportid: document.querySelector('#csoport').value,
        hatarido: document.querySelector('#hatarido').value,
    };
    async function kuldes(szotar) {
        const response = await fetch(`${window.location.origin}/${hazioldalurl()}/api/post/kituzes/szervezeti/`, {
            method: 'POST',
            headers: {'Content-type': 'application/json', 'X-CSRFToken': csrftoken},
            body: JSON.stringify(szotar),
        });
        const szoveg = await response.text();
        let eredmeny;
        try {
            eredmeny = JSON.parse(szoveg);
        } catch (hiba) {
            throw new Error(`A szerver nem JSON-választ adott (HTTP ${response.status}).`);
        }
        if (!response.ok) throw new Error(`HTTP ${response.status}: ${eredmeny.uzenet || 'Váratlan szerverhiba.'}`);
        return eredmeny;
    }
    try {
        allapot.textContent = 'Adatok ellenőrzése…';
        naplozas('Szervezeti kitűzés: adatok ellenőrzése.');
        const elokeszites = await kuldes({...adatok, elokeszites: true});
        naplozas(`Ellenőrzés kész, ${elokeszites.diakok.length} tanuló feldolgozása következik.`);
        for (const [index, diak] of elokeszites.diakok.entries()) {
            allapot.textContent = `Feldolgozás: ${index + 1}/${elokeszites.diakok.length} – ${diak.nev}. Kérlek, ne zárd be az oldalt.`;
            naplozas(allapot.textContent);
            try {
                const eredmeny = await kuldes({...adatok, diakid: diak.id});
                naplozas(eredmeny.uzenet);
            } catch (hiba) {
                naplozas(`${diak.nev}: ${hiba.message} A repó már létrejöhetett; ellenőrizd az eredményt újrapróbálás előtt.`, true);
            }
        }
        allapot.textContent = 'A feldolgozás befejeződött.';
        naplozas(allapot.textContent);
    } catch (hiba) {
        allapot.textContent = 'A feldolgozás nem indult el.';
        naplozas(hiba.message || 'Az ellenőrzés sikertelen.', true);
    } finally {
        gombok.forEach(gomb => gomb.disabled = false);
    }
}

async function create_temakor(){
    let url = `${window.location.origin}/${hazioldalurl()}/api/post/temakor/create/`;
    let szotar = {
        'nev':document.querySelector('#ujtema').value,
        'sorrend':document.querySelector('#ujtemaorder').value,
    };
    let res = await kuldo_fetch(url, szotar);
    alert(res);
}

async function create_feladat(){
    let url = `${window.location.origin}/${hazioldalurl()}/api/post/feladat/create/`;
    let szotar = {
        'nev':ujfeladat.value,
        'url':ujfeladatURL.value,
        'temaid':ujfeladattemakore.value,
    };
    let res = await kuldo_fetch(url, szotar);
    alert(res);
}